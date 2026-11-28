"""Calibrated Windows desktop observation for the lifetime of a native hook test."""

import ctypes
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from ctypes import wintypes


@contextmanager
def window_events() -> Iterator[tuple[dict[int, str], Callable[[], None]]]:
    user = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(
        None,
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.HWND,
        wintypes.LONG,
        wintypes.LONG,
        wintypes.DWORD,
        wintypes.DWORD,
    )
    shown: dict[int, str] = {}
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]

    def on_show(
        hook: int,
        event: int,
        window: int,
        object_id: int,
        child_id: int,
        thread_id: int,
        timestamp: int,
    ) -> None:
        if object_id == 0 and child_id == 0:
            name = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(window, name, len(name))
            shown[window] = name.value

    callback = callback_type(on_show)
    user.SetWinEventHook.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HMODULE,
        callback_type,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    user.SetWinEventHook.restype = wintypes.HANDLE
    user.UnhookWinEvent.argtypes = [wintypes.HANDLE]
    user.PeekMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG),
        wintypes.HWND,
        wintypes.UINT,
        wintypes.UINT,
        wintypes.UINT,
    ]
    user.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
    user.DispatchMessageW.restype = ctypes.c_ssize_t
    hook = user.SetWinEventHook(0x8002, 0x8002, None, callback, 0, 0, 0)
    assert hook
    # Calibrate the observer with a deliberately off-screen, non-activating
    # window. A test on a desktop where show events cannot be seen must fail.
    user.CreateWindowExW.argtypes = [
        wintypes.DWORD,
        wintypes.LPCWSTR,
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.HWND,
        wintypes.HMENU,
        wintypes.HINSTANCE,
        wintypes.LPVOID,
    ]
    user.CreateWindowExW.restype = wintypes.HWND
    user.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user.DestroyWindow.argtypes = [wintypes.HWND]
    sentinel = user.CreateWindowExW(
        0x08000080,
        "STATIC",
        "hook observer",
        0x80000000,
        -32000,
        -32000,
        1,
        1,
        None,
        None,
        None,
        None,
    )
    assert sentinel
    user.ShowWindow(sentinel, 4)

    def pump() -> None:
        message = wintypes.MSG()
        while user.PeekMessageW(ctypes.byref(message), None, 0, 0, 1):
            user.DispatchMessageW(ctypes.byref(message))

    try:
        yield shown, pump
        pump()
        assert sentinel in shown, "this desktop did not deliver the calibration event"
    finally:
        user.DestroyWindow(sentinel)
        user.UnhookWinEvent(hook)
