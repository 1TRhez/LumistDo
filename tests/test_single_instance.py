"""单实例锁与本机唤醒通道测试。"""

import os
import sys
import subprocess
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from lumistdo.single_instance import SingleInstance


def _app():
    return QApplication.instance() or QApplication(sys.argv)


def _notify_from_second_process(data_dir, timeout_ms=3000):
    """真实第二进程通过本机套接字通知；父进程继续泵 Qt 事件模拟旧实例。"""
    code = (
        "import sys\n"
        "from pathlib import Path\n"
        "from PySide6.QtCore import QCoreApplication\n"
        "from lumistdo.single_instance import SingleInstance\n"
        "app = QCoreApplication([])\n"
        "ok = SingleInstance(Path(sys.argv[1])).notify_running(int(sys.argv[2]))\n"
        "raise SystemExit(0 if ok else 3)\n"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", code, str(data_dir), str(timeout_ms)],
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    deadline = time.monotonic() + timeout_ms / 1000.0 + 3.0
    while process.poll() is None and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.005)
    if process.poll() is None:
        process.kill()
    out, err = process.communicate(timeout=5)
    assert process.returncode != 3, f"notify_running 没有收到旧实例回执: {err}"
    assert process.returncode == 0, f"第二实例异常退出 {process.returncode}: {err}"
    QApplication.processEvents()
    return out, err


def test_second_instance_notifies_first_and_waits_for_ack(tmp_path):
    _app()
    data_dir = tmp_path / "data"
    first = SingleInstance(data_dir)
    second = SingleInstance(data_dir)
    try:
        assert first.try_acquire()
        assert not second.try_acquire(), "同一数据目录不应同时拿到两个实例锁"
        assert first.listen()
        woken = []
        first.activation_requested.connect(lambda: woken.append("show"))

        _notify_from_second_process(data_dir)
        assert woken == ["show"], "收到回执前必须已经同步发出激活请求"

        # 同一个监听端可反复处理后续启动（例如窗口进入托盘后再次双击）。
        _notify_from_second_process(data_dir)
        assert woken == ["show", "show"]
    finally:
        second.close()
        first.close()


def test_missing_wake_channel_returns_false_without_hanging(tmp_path):
    instance = SingleInstance(tmp_path / "data")
    started = time.monotonic()
    assert instance.notify_running(80) is False
    assert time.monotonic() - started < 1.0
    instance.close()


def test_listen_can_be_called_again_after_close(tmp_path):
    instance = SingleInstance(tmp_path / "data")
    assert instance.try_acquire()
    try:
        assert instance.listen() is True
        assert instance.listen() is True, "已监听时应直接成功，不重建端点"
        instance.close()
        assert instance.listen() is True, "关闭后应能在同一路径重新监听"
    finally:
        instance.close()
