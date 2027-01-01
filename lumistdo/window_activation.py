"""把窗口真正带到前台（Windows）。

仅调用 SetForegroundWindow 不够：用户从资源管理器启动第二个实例时，
拥有前台权限的是新进程，旧实例仍可能被系统的前台锁挡住。这里先临时
抬成置顶再恢复普通层，并在必要时短暂共享前台线程的输入队列，最后才
请求激活。所有调用都是尽力而为，失败不会影响窗口显示或数据。
"""

import ctypes
import sys

if sys.platform == "win32":
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32")
    _user32.GetForegroundWindow.restype = ctypes.c_void_p
    _user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    _user32.GetWindowThreadProcessId.restype = ctypes.c_uint
    _user32.AttachThreadInput.argtypes = [ctypes.c_uint, ctypes.c_uint, ctypes.c_int]
    _user32.AttachThreadInput.restype = ctypes.c_int
    _user32.BringWindowToTop.argtypes = [ctypes.c_void_p]
    _user32.BringWindowToTop.restype = ctypes.c_int
    _user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
    _user32.SetForegroundWindow.restype = ctypes.c_int
    _user32.SetActiveWindow.argtypes = [ctypes.c_void_p]
    _user32.SetActiveWindow.restype = ctypes.c_void_p
    _user32.SetFocus.argtypes = [ctypes.c_void_p]
    _user32.SetFocus.restype = ctypes.c_void_p
    _user32.SetWindowPos.argtypes = [
        ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.c_uint,
    ]
    _user32.SetWindowPos.restype = ctypes.c_int
    _user32.AllowSetForegroundWindow.argtypes = [ctypes.c_uint]
    _user32.AllowSetForegroundWindow.restype = ctypes.c_int
    _kernel32.GetCurrentThreadId.restype = ctypes.c_uint
else:
    _user32 = None
    _kernel32 = None

_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_ASFW_ANY = 0xFFFFFFFF


def allow_foreground_transfer() -> bool:
    """新实例在通知旧实例前，把系统授予自己的前台权限交给它。

    从资源管理器/开始菜单正常启动时新进程拥有该权限；后台脚本启动时
    系统可能拒绝，旧实例仍会尝试其它方式显示，不会因此报错退出。
    """
    if _user32 is None:
        return False
    try:
        return bool(_user32.AllowSetForegroundWindow(_ASFW_ANY))
    except (AttributeError, OSError):
        return False


def bring_window_to_front(hwnd: int, *, keep_topmost: bool = False) -> bool:
    """把已显示的 *hwnd* 提到最前并激活；返回最终是否拿到前台。

    keep_topmost=True 用于「始终置顶」窗口：保留 WS_EX_TOPMOST。
    其它层级临时置顶再取消，绕开后台进程被前台锁挡住的情况；置底窗口
    临时让行时由调用方暂停沉底，失焦后再恢复正常层级。
    """
    if _user32 is None or not hwnd:
        return False
    try:
        fg_before = _user32.GetForegroundWindow()
        # 已经在前台时不要再改 topmost（会无谓扰动用户层级），但仍要在下面
        # 显式调用 SetForegroundWindow。仅“碰巧”成为前台的窗口，在刚启动的
        # 第二实例退出后可能被系统交还前台；显式认领后，置底窗口不会立刻
        # 又被失焦计时压回去。
        if not keep_topmost and fg_before != hwnd:
            flags = _SWP_NOSIZE | _SWP_NOMOVE | _SWP_NOACTIVATE
            _user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0, flags)
            _user32.SetWindowPos(hwnd, _HWND_NOTOPMOST, 0, 0, 0, 0, flags)

        foreground = _user32.GetForegroundWindow()
        foreground_thread = (
            _user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        )
        current_thread = int(_kernel32.GetCurrentThreadId())
        attached = False
        if foreground_thread and foreground_thread != current_thread:
            attached = bool(_user32.AttachThreadInput(
                current_thread, foreground_thread, True,
            ))
        try:
            _user32.BringWindowToTop(hwnd)
            _user32.SetForegroundWindow(hwnd)
            _user32.SetActiveWindow(hwnd)
            _user32.SetFocus(hwnd)
        finally:
            if attached:
                _user32.AttachThreadInput(current_thread, foreground_thread, False)
        return _user32.GetForegroundWindow() == hwnd
    except (AttributeError, OSError):
        return False
