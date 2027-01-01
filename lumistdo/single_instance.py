"""单实例锁与进程间唤醒。

锁防止多开程序导致两个实例互相覆盖数据文件；本机套接字让用户再次启动
程序时，能够把已经在运行（可能藏在托盘里）的窗口重新唤到面前，而不是
只弹一句“已在运行”然后什么也不做。
"""

import hashlib
import os
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

_WAKE_REQUEST = b"show\n"
_WAKE_REPLY = b"ok\n"
_MAX_REQUEST_BYTES = 64


class SingleInstance(QObject):
    """进程存活期间持有锁文件；并提供只在本机、本用户内可用的唤醒通道。"""

    activation_requested = Signal()

    def __init__(self, data_dir: Path):
        super().__init__()
        data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = QLockFile(str(data_dir / "app.lock"))
        self._lock.setStaleLockTime(0)  # 崩溃残留锁由 QLockFile 自动识别清理
        # 每个数据目录一条独立的通道：便携版与安装版各用各的，互不干扰。
        # Windows 路径大小写不敏感，normcase 后同一目录才一定得到同一个名字。
        try:
            identity = os.path.normcase(str(data_dir.resolve()))
        except OSError:
            identity = os.path.normcase(str(data_dir.absolute()))
        digest = hashlib.sha256(identity.encode("utf-8")).hexdigest()[:24]
        self._server_name = f"lumistdo-{digest}"
        self._server = None
        self._sockets = set()
        self._buffers = {}

    def try_acquire(self, timeout_ms: int = 0) -> bool:
        # 0 = 不等待,拿不到立即返回;重启场景传正值等待旧进程释放锁
        return self._lock.tryLock(timeout_ms)

    # ---- 首个实例：监听唤醒请求 ----
    def listen(self) -> bool:
        """拿到锁之后调用；返回 False 只表示唤醒通道不可用，不影响单实例保护。"""
        if self._server is not None and self._server.isListening():
            return True
        # 非 Windows 上异常退出可能留下套接字文件；此刻我们已持有实例锁，
        # 所以这里清理的不可能是另一个存活实例的监听端点。
        QLocalServer.removeServer(self._server_name)
        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        server.newConnection.connect(self._on_new_connection)
        if not server.listen(self._server_name):
            server.deleteLater()
            return False
        self._server = server
        return True

    def _on_new_connection(self):
        if self._server is None:
            return
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            if sock is None:
                break
            self._sockets.add(sock)
            self._buffers[sock] = bytearray()
            sock.readyRead.connect(lambda s=sock: self._read_wake(s))
            sock.disconnected.connect(lambda s=sock: self._drop_socket(s))
            if sock.bytesAvailable():
                self._read_wake(sock)

    def _read_wake(self, sock):
        buf = self._buffers.get(sock)
        if buf is None:
            return
        buf.extend(bytes(sock.readAll()))
        if b"\n" not in buf:
            if len(buf) > _MAX_REQUEST_BYTES:
                sock.disconnectFromServer()
            return
        line = bytes(buf).split(b"\n", 1)[0].strip()
        if line == _WAKE_REQUEST.strip():
            # 直接连接：槽函数返回之前就已经把窗口唤出；随后再回执，
            # 让二次启动的进程能确认“旧实例确实处理了”，而不是只写进了管道。
            self.activation_requested.emit()
            if sock.state() == QLocalSocket.LocalSocketState.ConnectedState:
                sock.write(_WAKE_REPLY)
                sock.flush()
        sock.disconnectFromServer()

    def _drop_socket(self, sock):
        self._buffers.pop(sock, None)
        self._sockets.discard(sock)
        try:
            sock.deleteLater()
        except RuntimeError:
            pass

    def close(self):
        """停止监听（退出或测试收尾）；已持有的实例锁仍由 QLockFile 管理。"""
        for sock in list(self._sockets):
            try:
                sock.abort()
            except RuntimeError:
                pass
            self._drop_socket(sock)
        if self._server is not None:
            self._server.close()
            self._server.deleteLater()
            self._server = None

    # ---- 后续实例：请首个实例把窗口显示出来 ----
    def notify_running(self, timeout_ms: int = 1800) -> bool:
        """通知正在运行的实例显示窗口；收到确认回执才返回 True。"""
        timeout_ms = max(1, int(timeout_ms))
        deadline = time.monotonic() + timeout_ms / 1000.0
        sock = QLocalSocket()
        connected = False
        # 旧实例刚拿到锁时可能还没来得及 listen；在总时限内重试连接。
        while True:
            sock.connectToServer(self._server_name)
            remaining_ms = max(1, int((deadline - time.monotonic()) * 1000))
            if sock.waitForConnected(min(remaining_ms, 200)):
                connected = True
                break
            if time.monotonic() >= deadline:
                break
            time.sleep(0.02)
        if not connected:
            return False
        try:
            sock.write(_WAKE_REQUEST)
            sock.flush()
            reply = bytearray()
            while b"\n" not in reply and len(reply) <= _MAX_REQUEST_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                if sock.bytesAvailable() == 0:
                    if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                        break
                    if not sock.waitForReadyRead(max(1, int(remaining * 1000))):
                        if sock.state() == QLocalSocket.LocalSocketState.UnconnectedState:
                            break
                        continue
                reply.extend(bytes(sock.readAll()))
            return bytes(reply).split(b"\n", 1)[0].strip() == _WAKE_REPLY.strip()
        finally:
            sock.disconnectFromServer()
