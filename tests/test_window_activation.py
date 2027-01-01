"""原生前台唤回的单元测试（不弹真窗口，不扰动当前桌面的前台窗口）。"""

import lumistdo.window_activation as activation


class _FakeUser32:
    def __init__(self, foreground, foreground_thread=88):
        self.foreground = foreground
        self.foreground_thread = foreground_thread
        self.calls = []

    def GetForegroundWindow(self):
        return self.foreground

    def GetWindowThreadProcessId(self, hwnd, out):
        self.calls.append(("GetWindowThreadProcessId", hwnd))
        return self.foreground_thread

    def SetWindowPos(self, hwnd, insert_after, *args):
        self.calls.append(("SetWindowPos", hwnd, insert_after))
        return 1

    def AttachThreadInput(self, source, target, attach):
        self.calls.append(("AttachThreadInput", source, target, attach))
        return 1

    def BringWindowToTop(self, hwnd):
        self.calls.append(("BringWindowToTop", hwnd))
        return 1

    def SetForegroundWindow(self, hwnd):
        self.calls.append(("SetForegroundWindow", hwnd))
        self.foreground = hwnd
        return 1

    def SetActiveWindow(self, hwnd):
        self.calls.append(("SetActiveWindow", hwnd))
        return hwnd

    def SetFocus(self, hwnd):
        self.calls.append(("SetFocus", hwnd))
        return hwnd

    def AllowSetForegroundWindow(self, process_id):
        self.calls.append(("AllowSetForegroundWindow", process_id))
        return 1


class _FakeKernel32:
    def GetCurrentThreadId(self):
        return 77


def _method_calls(fake):
    return [call[0] for call in fake.calls]


def test_background_process_is_attached_then_detached(monkeypatch):
    hwnd = 0x1234
    fake = _FakeUser32(foreground=0x9999)
    monkeypatch.setattr(activation, "_user32", fake)
    monkeypatch.setattr(activation, "_kernel32", _FakeKernel32())

    assert activation.bring_window_to_front(hwnd) is True

    names = _method_calls(fake)
    assert names[:2] == ["SetWindowPos", "SetWindowPos"]
    assert [call[2] for call in fake.calls[:2]] == [-1, -2]
    assert names[3:] == [
        "AttachThreadInput",
        "BringWindowToTop",
        "SetForegroundWindow",
        "SetActiveWindow",
        "SetFocus",
        "AttachThreadInput",
    ]
    assert fake.calls[2] == ("GetWindowThreadProcessId", 0x9999)
    assert fake.calls[3] == ("AttachThreadInput", 77, 88, True)
    assert fake.calls[-1] == ("AttachThreadInput", 77, 88, False)


def test_already_foreground_is_still_explicitly_reclaimed(monkeypatch):
    """修复回归：第二实例退出时，只是碰巧激活的旧窗口会掉回后台。

    即使进入函数时已是前台，也必须显式调用 SetForegroundWindow 认领；
    但不能无谓地切换 topmost，否则会打乱用户已有的置顶状态。
    """
    hwnd = 0x1234
    for keep_topmost in (False, True):
        fake = _FakeUser32(foreground=hwnd, foreground_thread=77)
        monkeypatch.setattr(activation, "_user32", fake)
        monkeypatch.setattr(activation, "_kernel32", _FakeKernel32())

        assert activation.bring_window_to_front(hwnd, keep_topmost=keep_topmost) is True
        names = _method_calls(fake)
        assert "SetForegroundWindow" in names
        assert "BringWindowToTop" in names
        assert "SetWindowPos" not in names
        assert "AttachThreadInput" not in names


def test_activation_failure_still_detaches_input(monkeypatch):
    fake = _FakeUser32(foreground=0x9999)

    def fail(hwnd):
        raise OSError("foreground denied")

    fake.SetForegroundWindow = fail
    monkeypatch.setattr(activation, "_user32", fake)
    monkeypatch.setattr(activation, "_kernel32", _FakeKernel32())

    assert activation.bring_window_to_front(0x1234) is False
    assert fake.calls[-1] == ("AttachThreadInput", 77, 88, False)


def test_foreground_transfer_is_best_effort(monkeypatch):
    fake = _FakeUser32(foreground=0)
    monkeypatch.setattr(activation, "_user32", fake)
    assert activation.allow_foreground_transfer() is True
    assert fake.calls == [("AllowSetForegroundWindow", 0xFFFFFFFF)]

    monkeypatch.setattr(activation, "_user32", None)
    monkeypatch.setattr(activation, "_kernel32", None)
    assert activation.allow_foreground_transfer() is False
    assert activation.bring_window_to_front(0x1234) is False
    assert activation.bring_window_to_front(0) is False
