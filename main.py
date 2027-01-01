"""LumistDo(览明贴)桌面任务便签 —— 入口。

运行:python main.py
数据存于 %APPDATA%\\LumistDo。
"""

import os
import sys
import traceback
from datetime import datetime

from PySide6.QtCore import QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from lumistdo.app_paths import (
    DATA_DIR, SETTINGS_FILE, TASKS_FILE, icon_file,
)
from lumistdo.app_settings import AppSettings
from lumistdo import dialogs
from lumistdo.i18n import product_name, set_language, t
from lumistdo.main_window import MainWindow
from lumistdo.single_instance import SingleInstance
from lumistdo.task_store import TaskStore
from lumistdo.window_activation import allow_foreground_transfer


ICON_FILE = icon_file()
CRASH_LOG = DATA_DIR / "crash.log"
MAX_CRASH_LOG_BYTES = 256 * 1024


def _handle_exception(exc_type, exc_value, exc_tb):
    """全局崩溃兜底:堆栈追加写入 crash.log,并给用户一个提示。"""
    try:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        # 超过体积上限时只保留后半部分,避免无限增长
        if CRASH_LOG.exists() and CRASH_LOG.stat().st_size > MAX_CRASH_LOG_BYTES:
            old = CRASH_LOG.read_text(encoding="utf-8", errors="replace")
            CRASH_LOG.write_text(old[len(old) // 2:], encoding="utf-8")
        with CRASH_LOG.open("a", encoding="utf-8") as f:
            f.write(f"\n===== {datetime.now().isoformat()} =====\n")
            f.write("".join(traceback.format_exception(exc_type, exc_value, exc_tb)))
    except OSError:
        pass
    dialogs.critical(
        None, product_name(), t("app.crash"),
    )
    sys.__excepthook__(exc_type, exc_value, exc_tb)


def main():
    sys.excepthook = _handle_exception
    app = QApplication(sys.argv)
    app.setApplicationName("LumistDo")
    # 界面语言在构建任何窗口前确定(改语言后重启生效)
    set_language(AppSettings.load(SETTINGS_FILE).language)
    if ICON_FILE.exists():
        app.setWindowIcon(QIcon(str(ICON_FILE)))
    # 单实例保护:测试环境可设 LUMISTDO_SKIP_SINGLE_INSTANCE=1 跳过;
    # --restarting 为自动重启的新进程,等待旧进程释放锁而不是立即报错
    guard = None
    restarting = "--restarting" in sys.argv
    if not os.environ.get("LUMISTDO_SKIP_SINGLE_INSTANCE"):
        guard = SingleInstance(DATA_DIR)
        if not guard.try_acquire(5000 if restarting else 0):
            # 已有实例：请它把可能藏在托盘/其他窗口后面的主窗唤出来。
            # 只有唤醒通道也确实不可用（旧版或异常状态）才退回提示框。
            # 新进程通常拥有前台权限，先交给旧实例再发请求。
            allow_foreground_transfer()
            if guard.notify_running():
                return
            dialogs.information(
                None, product_name(),
                t("app.running", name=product_name()),
            )
            return
    store = TaskStore(TASKS_FILE)
    window = MainWindow(store, settings_path=SETTINGS_FILE)
    if guard is not None:
        # 监听失败不挡住启动：单实例保护仍然有效，只是二次启动会退回提示框。
        guard.listen()
        guard.activation_requested.connect(window._show_and_raise)
    window.show()
    if store.load_warning:
        QTimer.singleShot(
            0,
            lambda: dialogs.warning(
                window, t("app.data_warning"), store.load_warning,
            ),
        )
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
