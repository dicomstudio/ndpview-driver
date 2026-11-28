import argparse
import math
import os
import subprocess
from pathlib import Path
from typing import List


DEFAULT_NDPVIEW = "c:/Program Files/Hamamatsu/NDP.view/NDPView2.exe"
WM_SYSCOMMAND = 0x0112
SC_CLOSE = 0xF060


def ndpi_file(value: str) -> Path:
    path = Path(value)
    if path.suffix.lower() != ".ndpi":
        raise argparse.ArgumentTypeError("file must have an .ndpi extension")
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"file does not exist: {path}")
    return path.resolve()


def non_negative_seconds(value: str) -> float:
    try:
        seconds = float(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "delay must be a non-negative number"
        ) from error
    if not math.isfinite(seconds) or seconds < 0:
        raise argparse.ArgumentTypeError("delay must be a non-negative number")
    return seconds


def request_window_close(process_id: int) -> None:
    """Request a normal close of a visible window belonging to the viewer process."""
    if os.name != "nt":
        raise OSError("--exit is only supported on Windows")

    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    callback_type = ctypes.WINFUNCTYPE(
        wintypes.BOOL, wintypes.HWND, wintypes.LPARAM
    )
    process_windows = []

    def collect_process_windows(window: int, _parameter: int) -> bool:
        window_process_id = wintypes.DWORD()
        user32.GetWindowThreadProcessId(
            window, ctypes.byref(window_process_id)
        )
        if window_process_id.value == process_id and user32.IsWindowVisible(window):
            process_windows.append(window)
        return True

    callback = callback_type(collect_process_windows)
    user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
    user32.EnumWindows.restype = wintypes.BOOL
    user32.GetWindowThreadProcessId.argtypes = [
        wintypes.HWND,
        ctypes.POINTER(wintypes.DWORD),
    ]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsWindowVisible.restype = wintypes.BOOL
    user32.PostMessageW.argtypes = [
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    ]
    user32.PostMessageW.restype = wintypes.BOOL

    if not user32.EnumWindows(callback, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    if not process_windows:
        raise OSError(f"no visible window found for process {process_id}")
    if not user32.PostMessageW(
        process_windows[0], WM_SYSCOMMAND, SC_CLOSE, 0
    ):
        raise ctypes.WinError(ctypes.get_last_error())


def run_with_delayed_exit(command: List[str], delay: float) -> int:
    process = subprocess.Popen(command)
    try:
        return process.wait(timeout=delay)
    except subprocess.TimeoutExpired:
        request_window_close(process.pid)
        return process.wait()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Start Hamamatsu NDP.view2, optionally opening an NDPI file."
    )
    parser.add_argument(
        "--ndpview",
        default=DEFAULT_NDPVIEW,
        help=f"path to NDP.view2 (default: {DEFAULT_NDPVIEW})",
    )
    parser.add_argument(
        "--exit",
        action="store_true",
        help="close the viewer after a delay (default: 5 seconds)",
    )
    parser.add_argument(
        "--exit-delay",
        type=non_negative_seconds,
        metavar="SECONDS",
        help="delay before closing the viewer with --exit (default: 5)",
    )
    parser.add_argument(
        "file",
        nargs="?",
        type=ndpi_file,
        help="optional NDPI file to open",
    )
    args = parser.parse_args()

    if args.exit_delay is not None and not args.exit:
        parser.error("--exit-delay requires --exit")

    command = [args.ndpview]
    if args.file is not None:
        command.append(str(args.file))

    try:
        if args.exit:
            delay = args.exit_delay if args.exit_delay is not None else 5.0
            return run_with_delayed_exit(command, delay)
        return subprocess.run(command, check=False).returncode
    except OSError as error:
        parser.error(f"could not launch NDP.view2: {error}")


if __name__ == "__main__":
    raise SystemExit(main())
