"""窗口唤回的回归测试：置底、托盘与任务栏重登记不能把主窗口弄丢。"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import sys

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtWidgets import QApplication

from lumistdo import global_hotkeys
from lumistdo.main_window import MainWindow
from lumistdo.task_store import TaskStore


@pytest.fixture
def app():
    return QApplication.instance() or QApplication(sys.argv)


@pytest.fixture(autouse=True)
def _no_platform_side_effects(app, monkeypatch):
    monkeypatch.setattr(global_hotkeys, "supported", lambda: False)
    monkeypatch.setattr(
        "lumistdo.tray_icon.QSystemTrayIcon.isSystemTrayAvailable",
        staticmethod(lambda: True),
    )
    yield
    for widget in list(QApplication.topLevelWidgets()):
        if widget.isVisible():
            widget.close()
    app.processEvents()


def _pinned_bottom_window(app, tmp_path):
    store = TaskStore(tmp_path / "tasks.json")
    window = MainWindow(store, settings_path=tmp_path / "settings.json")
    window.show()
    app.processEvents()
    window.set_always_on_bottom(True)
    app.processEvents()
    return window


def test_first_tray_click_on_pinned_bottom_raises_instead_of_hiding(app, tmp_path):
    """置底且可见不等于用户能看见：第一次点托盘应唤回，不能 hide。"""
    window = _pinned_bottom_window(app, tmp_path)
    calls = []
    window._apply_z_order = lambda: calls.append(window._bottom_suspended) or True

    window.toggle_visible()
    app.processEvents()

    assert window.isVisible(), "置底时第一次点托盘把窗口藏掉了"
    assert window._bottom_suspended is True
    assert all(suspended for suspended in calls), (
        f"唤出过程中延迟的层级校正又把窗口压回底层: {calls}"
    )


def test_temporarily_raised_bottom_window_can_be_hidden_by_second_click(app, tmp_path):
    window = _pinned_bottom_window(app, tmp_path)

    window.toggle_visible()
    assert window.isVisible() and window._bottom_suspended
    window.toggle_visible()
    app.processEvents()

    assert not window.isVisible(), "正在临时唤回的置底窗口第二次点托盘没有收起"
    assert window._bottom_suspended is False
    assert not window._bottom_resume_timer.isActive()


def test_pinned_bottom_window_sinks_again_after_deactivation(app, tmp_path, monkeypatch):
    window = _pinned_bottom_window(app, tmp_path)
    window.toggle_visible()
    app.processEvents()
    assert window._bottom_suspended

    # offscreen 平台的活动窗口状态不可靠，直接模拟用户点到了别的程序。
    monkeypatch.setattr(window, "isActiveWindow", lambda: False)
    calls = []
    window._apply_z_order = lambda: calls.append(window._bottom_suspended) or True
    app.sendEvent(window, QEvent(QEvent.WindowDeactivate))

    assert window._bottom_resume_timer.isActive()
    window._resume_pinned_bottom()
    assert window._bottom_suspended is False
    assert calls == [False], "临时唤回结束后没有重新置底"
    assert window.isVisible()

    # 恢复沉底后，再点托盘要能重新把它带到前面，而不是误判成“可见→hide”。
    window.toggle_visible()
    assert window._bottom_suspended is True
    assert window.isVisible()


def test_reregister_for_taskbar_does_not_cancel_temporary_raise(app, tmp_path):
    """内部 hide→show 重登记任务栏不是用户离开，不能触发重新沉底。"""
    window = _pinned_bottom_window(app, tmp_path)
    window.toggle_visible()
    app.processEvents()
    calls = []
    window._apply_z_order = lambda: calls.append(window._bottom_suspended) or True

    window._reregister_for_taskbar()
    app.processEvents()

    assert window.isVisible()
    assert window._bottom_suspended is True
    assert not window._bottom_resume_timer.isActive()
    assert window._reregistering is False
    assert all(calls), f"任务栏重登记的显示流程把窗口压回了底层: {calls}"


def test_explicit_layer_change_clears_temporary_raise(app, tmp_path):
    window = _pinned_bottom_window(app, tmp_path)
    window.toggle_visible()
    assert window._bottom_suspended is True

    window.set_always_on_bottom(False)
    assert window._bottom_suspended is False
    assert not window._bottom_resume_timer.isActive()

    window.set_always_on_bottom(True)
    assert window._bottom_suspended is False, "显式选择置底应立即沉底，不能沿用临时唤回"


def test_show_and_raise_restores_minimized_window(app, tmp_path):
    window = _pinned_bottom_window(app, tmp_path)
    window.showMinimized()
    app.processEvents()
    assert window.isMinimized()

    window.toggle_visible()
    app.processEvents()

    assert window.isVisible()
    assert not window.isMinimized()
    assert window._bottom_suspended is True
