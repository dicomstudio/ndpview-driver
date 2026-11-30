import argparse
import asyncio
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from difflib import SequenceMatcher
from pathlib import Path
from statistics import median
from typing import Dict, List, Optional, Tuple, Union


DEFAULT_NDPVIEW = "c:/Program Files/Hamamatsu/NDP.view/NDPView2.exe"
WM_CLOSE = 0x0010
SETTINGS_TIMEOUT = 30.0
WINDOW_CLOSE_TIMEOUT = 30.0
SETTINGS_RENDER_DELAY = 0.5
VIEWER_STARTUP_DELAY = 1.0
EXPORT_DIALOG_DELAY = 1.0
EXPORT_DIALOG_READ_ATTEMPTS = 3
EXPORT_FOLDER_NAVIGATION_DELAY = 1.0
EXPORT_COMPLETION_TIMEOUT = 1800.0
EXPORT_STABLE_DURATION = 0.5
EXPORT_POLL_INTERVAL = 0.1
EXPORT_FORMATS = {
    "jpeg": (0, (".jpg", ".jpeg")),
    "tiff": (1, (".tif", ".tiff")),
    "bmp": (2, (".bmp",)),
}
INFO_RENDER_DELAY = 0.5
CONTROLS_READ_ATTEMPTS = 3
INFO_FIELDS = (
    "Reference",
    "Filename",
    "Filesize",
    "Source size",
    "Image size",
    "Resolution",
    "Format",
    "Compression",
    "Source lens",
    "Focusing available",
    "Created in",
    "Scanner make",
    "Scanner model",
    "Scanner serial no",
    "Colour profile",
    "Creation date",
    "Focusing time",
    "Scanning time",
    "Writing time",
    "Total time",
)
# Positions measured from the maximized viewer; Settings and Controls are custom-rendered.
LANGUAGE_TAB_POSITION = (0.153, 0.521)
ENGLISH_LANGUAGE_POSITION = (0.395, 0.306)
EXPORT_FOCUS_POSITION = (0.2, 0.4)
CONTROLS_RESET_POSITION = (0.405, 0.386)
CONTROLS_PANEL_REGION = (0.36, 0.03, 0.53, 0.44)
COLOUR_PROFILE_LABEL_POSITION = (0.417, 0.323)
PROCESS_QUERY_INFORMATION = 0x0400
PROCESS_VM_READ = 0x0010
MINIDUMP_WITH_FULL_MEMORY = 0x00000002
# NDP.view2's Reset button restores Gamma Correction to 1.0.
CONTROLS_RESET_GAMMA = 1.0


def ndpview_environment() -> Dict[str, str]:
    environment = os.environ.copy()
    environment["LANG"] = "C"
    environment["LC_NUMERIC"] = "C"
    return environment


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


def parse_boolean(value: str) -> bool:
    normalized = value.strip().casefold()
    if normalized == "true":
        return True
    if normalized == "false":
        return False
    raise argparse.ArgumentTypeError("value must be true or false")


def parse_setting(value: str) -> Tuple[str, str]:
    try:
        name, setting_value = value.split("=", 1)
    except ValueError as error:
        raise argparse.ArgumentTypeError(
            "setting must be specified as KEY=VALUE"
        ) from error

    setting = (name.strip().lower(), setting_value.strip().lower())
    if setting != ("language", "english"):
        raise argparse.ArgumentTypeError(
            "supported setting is language=english"
        )
    return setting


def request_window_close(process_id: int) -> bool:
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
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.argtypes = [
            wintypes.DWORD,
            wintypes.BOOL,
            wintypes.DWORD,
        ]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        process_handle = kernel32.OpenProcess(0x00100000, False, process_id)
        if not process_handle:
            error = ctypes.get_last_error()
            if error == 87:
                return False
            raise ctypes.WinError(error)

        try:
            wait_result = kernel32.WaitForSingleObject(process_handle, 0)
            error = ctypes.get_last_error()
        finally:
            kernel32.CloseHandle(process_handle)

        if wait_result == 0:
            return False
        if wait_result == 258:
            raise OSError(
                f"process {process_id} is running but has no visible window"
            )
        raise ctypes.WinError(error)
    if not user32.PostMessageW(process_windows[0], WM_CLOSE, 0, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return True


def wait_for_windows_process_exit(process_id: int, timeout: float) -> None:
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL

    process_handle = kernel32.OpenProcess(0x00100000, False, process_id)
    if not process_handle:
        error = ctypes.get_last_error()
        if error == 87:
            return
        raise ctypes.WinError(error)

    try:
        wait_result = kernel32.WaitForSingleObject(
            process_handle, round(timeout * 1000)
        )
    finally:
        kernel32.CloseHandle(process_handle)

    if wait_result == 0:
        return
    if wait_result == 258:
        raise TimeoutError(
            f"viewer process {process_id} did not exit within "
            f"{timeout:g} seconds after the close request"
        )
    raise ctypes.WinError(ctypes.get_last_error())


def click_window_position(mouse, rectangle, position: Tuple[float, float]) -> None:
    mouse.click(
        coords=(
            rectangle.left + round(rectangle.width() * position[0]),
            rectangle.top + round(rectangle.height() * position[1]),
        )
    )


def wait_for_viewer_window(desktop):
    window = desktop.window(title="NDP.view 2")
    window.wait("exists visible enabled ready", timeout=SETTINGS_TIMEOUT)
    return window


def normalize_info_label(text: str) -> str:
    return "".join(character.casefold() for character in text if character.isalnum())


INFO_LABELS = {
    normalize_info_label(alias): field
    for field, aliases in {
        "Reference": ("Reference",),
        "Filename": ("Filename", "File name"),
        "Filesize": ("Filesize", "File size"),
        "Source size": ("Source size",),
        "Image size": ("Image size",),
        "Resolution": ("Resolution",),
        "Format": ("Format",),
        "Compression": ("Compression",),
        "Source lens": ("Source lens",),
        "Focusing available": ("Focusing available",),
        "Created in": ("Created in",),
        "Scanner make": ("Scanner make",),
        "Scanner model": ("Scanner model",),
        "Scanner serial no": ("Scanner serial no", "Scanner serial number"),
        "Colour profile": ("Colour profile", "Color profile"),
        "Creation date": ("Creation date",),
        "Focusing time": ("Focusing time",),
        "Scanning time": ("Scanning time",),
        "Writing time": ("Writing time",),
        "Total time": ("Total time",),
    }.items()
    for alias in aliases
}


def parse_info_ocr_lines(
    lines: List[Tuple[float, float, float, List[str]]]
) -> Dict[str, str]:
    fields = {}
    key_lines = []
    value_lines = []
    row_positions = []

    for y, left, right, words in lines:
        words = [word.strip() for word in words if word.strip()]
        for word_count in range(1, len(words) + 1):
            field = INFO_LABELS.get(
                normalize_info_label(" ".join(words[:word_count]))
            )
            if field is None:
                continue

            row_positions.append(y)
            value = " ".join(words[word_count:]).strip(" :\t")
            if value:
                fields[field] = value
            else:
                key_lines.append((y, field, right))
            break
        else:
            value = " ".join(words).strip()
            if value:
                value_lines.append((y, left, value))

    row_positions.sort()
    row_spacings = [
        following - previous
        for previous, following in zip(row_positions, row_positions[1:])
        if following > previous
    ]
    max_row_distance = max(8.0, median(row_spacings) * 0.55) if row_spacings else 8.0

    for y, field, key_right in key_lines:
        matches = [
            (abs(y - value_y), index, value)
            for index, (value_y, value_left, value) in enumerate(value_lines)
            if value_left >= key_right and abs(y - value_y) <= max_row_distance
        ]
        if matches:
            _, index, value = min(matches)
            fields[field] = value
            del value_lines[index]

    return {field: fields[field] for field in INFO_FIELDS if field in fields}


def normalize_info_values(info: Dict[str, str], filename: str) -> Dict[str, str]:
    normalized = dict(info)
    normalized["Filename"] = filename
    if "Reference" in normalized:
        normalized["Reference"] = re.sub(
            r"^subject(?=\s+ID#)", "Subject", normalized["Reference"], flags=re.IGNORECASE
        )
    if "Image size" in normalized:
        normalized["Image size"] = re.sub(
            r"\bPixels\b", "pixels", normalized["Image size"]
        )
    if "Scanner model" in normalized:
        normalized["Scanner model"] = re.sub(
            r"Nanozoomer", "NanoZoomer", normalized["Scanner model"], flags=re.IGNORECASE
        )

    lens = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s*[xX]", normalized.get("Source lens", "")
    )
    if lens:
        normalized["Source lens"] = f"{lens.group(1)}x"

    profile = re.fullmatch(
        r"(C\d+)\s+M[lI1]\s+(\d{2})\s+(.+)",
        normalized.get("Colour profile", ""),
    )
    if profile:
        normalized["Colour profile"] = (
            f"{profile.group(1)}_MI_{profile.group(2)} {profile.group(3)}"
        )

    if "Creation date" in normalized:
        normalized["Creation date"] = re.sub(
            r"\s*:\s*", ":", normalized["Creation date"]
        )
    for field in ("Focusing time", "Scanning time", "Writing time", "Total time"):
        if field in normalized:
            value = normalized[field]
            value = re.sub(r"^[lI]\s*m\b", "1 m", value)
            value = re.sub(r"^[oO]\s*s\b", "0 s", value)
            normalized[field] = value

    return normalized


def read_colour_profile_switch(
    image, label_left: float, label_y: float
) -> Optional[bool]:
    left, right, top, bottom = colour_profile_switch_bounds(
        image, label_left, label_y
    )
    width, height = image.size
    middle = (left + right) // 2
    x_margin = max(1, round(width * 0.004))
    y_margin = max(1, round(height * 0.003))

    def count_white_pixels(box: Tuple[int, int, int, int]) -> int:
        return sum(
            1
            for x in range(box[0], box[2])
            for y in range(box[1], box[3])
            if min(image.getpixel((x, y))) >= 210
        )

    left_count = count_white_pixels(
        (left + x_margin, top + y_margin, middle, bottom - y_margin)
    )
    right_count = count_white_pixels(
        (middle, top + y_margin, right - x_margin, bottom - y_margin)
    )
    strongest = max(left_count, right_count)
    if strongest < 4:
        return None
    if abs(left_count - right_count) < strongest * 0.35:
        raise ValueError("could not determine the Colour Profile toggle state")
    return right_count > left_count


def colour_profile_switch_bounds(
    image, label_left: float, label_y: float
) -> Tuple[int, int, int, int]:
    width, height = image.size
    return (
        round(label_left - width * 0.03),
        round(label_left - width * 0.004),
        round(label_y - height * 0.01),
        round(label_y + height * 0.01),
    )


def inspect_colour_profile_control(
    window,
) -> Tuple[Optional[bool], Tuple[float, float], float, float]:
    screenshot = window.capture_as_image().convert("RGB")
    if not controls_panel_visible_in_image(screenshot):
        raise ValueError("Image Controls panel is not visible")
    profile_left = screenshot.width * COLOUR_PROFILE_LABEL_POSITION[0]
    profile_y = screenshot.height * COLOUR_PROFILE_LABEL_POSITION[1]
    left, right, top, bottom = colour_profile_switch_bounds(
        screenshot, profile_left, profile_y
    )
    position = (
        (left + right) / (2 * screenshot.width),
        (top + bottom) / (2 * screenshot.height),
    )
    state = read_colour_profile_switch(screenshot, profile_left, profile_y)
    return state, position, profile_left, profile_y


# Detect the custom-rendered panel by its dark background, independent of OCR.
def controls_panel_visible_in_image(image) -> bool:
    width, height = image.size
    left = round(width * CONTROLS_PANEL_REGION[0])
    top = round(height * CONTROLS_PANEL_REGION[1])
    right = round(width * CONTROLS_PANEL_REGION[2])
    bottom = round(height * CONTROLS_PANEL_REGION[3])
    dark_pixels = 0
    total_pixels = 0
    for y in range(top, bottom, 4):
        for x in range(left, right, 4):
            total_pixels += 1
            if max(image.getpixel((x, y))) < 110:
                dark_pixels += 1
    return dark_pixels > total_pixels * 0.5


def image_controls_panel_visible(window) -> bool:
    screenshot = window.capture_as_image().convert("RGB")
    return controls_panel_visible_in_image(screenshot)


def extract_image_controls(
    window,
) -> Dict[str, Optional[Union[float, bool]]]:
    state, _, _, _ = inspect_colour_profile_control(window)
    return {
        "Default gamma": CONTROLS_RESET_GAMMA,
        "Colour profile": state,
    }


def recognize_image(image):
    try:
        from winsdk.windows.graphics.imaging import BitmapDecoder
        from winsdk.windows.media.ocr import OcrEngine
        from winsdk.windows.storage import StorageFile
    except ImportError as error:
        raise OSError(
            "Windows OCR is required for --info and --export; "
            "install project dependencies"
        ) from error

    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as image_file:
        image_path = Path(image_file.name)

    async def recognize():
        engine = OcrEngine.try_create_from_user_profile_languages()
        if engine is None:
            raise OSError("Windows has no installed OCR language")

        file = await StorageFile.get_file_from_path_async(str(image_path))
        stream = await file.open_read_async()
        try:
            decoder = await BitmapDecoder.create_async(stream)
            bitmap = await decoder.get_software_bitmap_async()
            result = await engine.recognize_async(bitmap)
        finally:
            stream.close()

        ocr_lines = []
        ocr_words = []
        for line in result.lines:
            words = sorted(
                line.words, key=lambda word: word.bounding_rect.x
            )
            if not words:
                continue
            rectangles = [word.bounding_rect for word in words]
            for word, rectangle in zip(words, rectangles):
                ocr_words.append(
                    (
                        rectangle.y + rectangle.height / 2,
                        rectangle.x,
                        rectangle.x + rectangle.width,
                        word.text,
                    )
                )
            y = sum(
                rectangle.y + rectangle.height / 2
                for rectangle in rectangles
            ) / len(rectangles)
            ocr_lines.append(
                (
                    y,
                    min(rectangle.x for rectangle in rectangles),
                    max(
                        rectangle.x + rectangle.width
                        for rectangle in rectangles
                    ),
                    [word.text for word in words],
                )
            )
        return ocr_lines, ocr_words

    try:
        image.save(str(image_path), format="PNG")
        return asyncio.run(recognize())
    finally:
        image_path.unlink()


def recognize_info_image(image) -> List[Tuple[float, float, float, List[str]]]:
    lines, _ = recognize_image(image)
    return lines


def find_export_ok_position(image) -> Tuple[float, float]:
    from PIL import Image

    width, height = image.size
    for left_fraction, top_fraction, right_fraction, bottom_fraction in (
        (0.15, 0.08, 0.85, 0.75),
        (0.30, 0.16, 0.70, 0.50),
    ):
        left, top = round(width * left_fraction), round(height * top_fraction)
        right, bottom = round(width * right_fraction), round(height * bottom_fraction)
        panel = image.crop((left, top, right, bottom))
        enlarged = panel.resize(
            (panel.width * 2, panel.height * 2), Image.Resampling.LANCZOS
        )
        lines, words = recognize_image(enlarged)
        titles = [
            (y, x)
            for y, x, _, text in lines
            if normalize_info_label(" ".join(text)) == "exportimage"
        ]
        buttons = []
        for y, x1, x2, text in words:
            label = text.strip().casefold()
            if label == "ok":
                buttons.append((y, (x1 + x2) / 2, "ok"))
            elif (
                5 <= len(label) <= 7
                and SequenceMatcher(None, label, "cancel").ratio() >= 0.8
            ):
                buttons.append((y, (x1 + x2) / 2, "cancel"))
        matches = set()
        for title_y, title_x in titles:
            for ok_y, ok_x, label in buttons:
                if (
                    label != "ok"
                    or not title_y < ok_y < title_y + enlarged.height * 0.7
                    or not title_x < ok_x < title_x + enlarged.width * 0.6
                ):
                    continue
                if any(
                    other_label == "cancel"
                    and ok_x < cancel_x < ok_x + enlarged.width * 0.3
                    and abs(cancel_y - ok_y) < enlarged.height * 0.025
                    for cancel_y, cancel_x, other_label in buttons
                ):
                    matches.add((ok_x, ok_y))
        if len(matches) > 1:
            break
        if matches:
            ok_x, ok_y = matches.pop()
            return ((left + ok_x / 2) / width, (top + ok_y / 2) / height)
    raise ValueError("could not uniquely locate the Export Image OK button")


def click_export_ok(window, mouse, rectangle) -> None:
    for attempt in range(EXPORT_DIALOG_READ_ATTEMPTS):
        image = window.capture_as_image().convert("RGB")
        try:
            position = find_export_ok_position(image)
        except ValueError as error:
            if attempt == EXPORT_DIALOG_READ_ATTEMPTS - 1:
                raise TimeoutError(str(error)) from error
            time.sleep(INFO_RENDER_DELAY)
            continue
        click_window_position(mouse, rectangle, position)
        return


def extract_image_info(window, allow_partial: bool = False) -> Dict[str, str]:
    from PIL import Image

    screenshot = window.capture_as_image().convert("RGB")
    enlarged = screenshot.resize(
        (screenshot.width * 2, screenshot.height * 2),
        Image.Resampling.BICUBIC,
    )
    info_panel = screenshot.crop(
        (
            round(screenshot.width * 0.2),
            round(screenshot.height * 0.25),
            round(screenshot.width * 0.6),
            round(screenshot.height * 0.75),
        )
    )
    enlarged_panel = info_panel.resize(
        (info_panel.width * 3, info_panel.height * 3),
        Image.Resampling.LANCZOS,
    )
    info = {}
    for image in (screenshot, enlarged, enlarged_panel):
        for field, value in parse_info_ocr_lines(
            recognize_info_image(image)
        ).items():
            if field not in info or len(value) > len(info[field]):
                info[field] = value

    missing_fields = [field for field in INFO_FIELDS if not info.get(field)]
    required = ("Filename", "Image size", "Compression")
    if missing_fields and (
        not allow_partial or any(not info.get(field) for field in required)
    ):
        raise TimeoutError(
            "could not extract Image Info fields: "
            + ", ".join(missing_fields)
        )
    if missing_fields:
        print(
            "Warning: Image Info fields not recognized (they may be absent or OCR may have failed): "
            + ", ".join(missing_fields),
            file=sys.stderr,
        )
    return {field: info[field] for field in INFO_FIELDS if field in info}


def find_dialog_control(dialog, automation_id, control_type):
    return next(
        (
            control
            for control in dialog.descendants(control_type=control_type)
            if control.element_info.automation_id == automation_id
        ),
        None,
    )


def wait_for_export_save_dialog(desktop):
    deadline = time.monotonic() + SETTINGS_TIMEOUT
    while True:
        for dialog in desktop.windows():
            file_name = find_dialog_control(dialog, "1001", "Edit")
            save_button = find_dialog_control(dialog, "1", "Button")
            cancel_button = find_dialog_control(dialog, "2", "Button")
            if file_name and save_button and cancel_button:
                return dialog, file_name

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("timed out waiting for the Windows Save dialog")
        time.sleep(min(0.1, remaining))


def wait_for_export_save_dialog_closed(desktop, dialog_handle) -> None:
    deadline = time.monotonic() + SETTINGS_TIMEOUT
    while True:
        save_dialog_open = any(
            window.handle == dialog_handle
            and window.is_visible()
            and find_dialog_control(window, "1001", "Edit")
            and find_dialog_control(window, "1", "Button")
            and find_dialog_control(window, "2", "Button")
            for window in desktop.windows()
        )
        if not save_dialog_open:
            return

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("timed out waiting for the Windows Save dialog to close")
        time.sleep(min(0.1, remaining))


def select_export_format(dialog, export_format: str) -> None:
    format_control = find_dialog_control(
        dialog, "FileTypeControlHost", "ComboBox"
    )
    if format_control is None:
        raise OSError("could not find the export format control")

    index, extensions = EXPORT_FORMATS[export_format]
    selected_text = format_control.selected_text() or ""
    if any(f"*{extension}" in selected_text.lower() for extension in extensions):
        return
    format_control.select(index)
    selected_text = format_control.selected_text() or ""
    if not any(f"*{extension}" in selected_text.lower() for extension in extensions):
        raise OSError(f"could not select export format: {export_format}")


def wait_for_export_completion(output_path: Path) -> None:
    deadline = time.monotonic() + EXPORT_COMPLETION_TIMEOUT
    last_signature = None
    stable_since = None

    while True:
        now = time.monotonic()
        if now >= deadline:
            raise TimeoutError(
                f"export did not finish within {EXPORT_COMPLETION_TIMEOUT:g} "
                f"seconds: {output_path}"
            )

        try:
            output_stat = output_path.stat()
        except FileNotFoundError:
            last_signature = None
            stable_since = None
        else:
            signature = (output_stat.st_size, output_stat.st_mtime_ns)
            if output_stat.st_size > 0:
                if signature != last_signature:
                    last_signature = signature
                    stable_since = now
                elif now - stable_since >= EXPORT_STABLE_DURATION:
                    return
            else:
                last_signature = None
                stable_since = None

        time.sleep(min(EXPORT_POLL_INTERVAL, deadline - now))


def run_settings(command: List[str], setting: Tuple[str, str]) -> int:
    if os.name != "nt":
        raise OSError("--settings is only supported on Windows")
    if setting != ("language", "english"):
        raise ValueError(f"unsupported setting: {setting[0]}={setting[1]}")

    try:
        from pywinauto import Desktop, mouse
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --settings; install project dependencies"
        ) from error

    process = subprocess.Popen(command, env=ndpview_environment())
    window = wait_for_viewer_window(Desktop(backend="win32"))
    viewer_process_id = window.process_id()
    window.maximize()
    window.set_focus()
    rectangle = window.rectangle()
    window.type_keys("p")

    time.sleep(SETTINGS_RENDER_DELAY)
    click_window_position(mouse, rectangle, LANGUAGE_TAB_POSITION)
    time.sleep(SETTINGS_RENDER_DELAY)
    click_window_position(mouse, rectangle, ENGLISH_LANGUAGE_POSITION)
    time.sleep(SETTINGS_RENDER_DELAY)

    return wait_for_process_exit(process, 0.0, viewer_process_id)


def wait_for_process_exit(
    process, delay: Optional[float] = None, viewer_process_id: Optional[int] = None
) -> int:
    if delay is None:
        return process.wait()

    target_process_id = viewer_process_id or process.pid
    if target_process_id != process.pid:
        time.sleep(delay)
    else:
        try:
            return process.wait(timeout=delay)
        except subprocess.TimeoutExpired:
            pass

    request_window_close(target_process_id)
    wait_for_windows_process_exit(target_process_id, WINDOW_CLOSE_TIMEOUT)
    try:
        return process.wait(timeout=WINDOW_CLOSE_TIMEOUT)
    except subprocess.TimeoutExpired as error:
        raise TimeoutError(
            f"launched process {process.pid} did not exit after the viewer closed"
        ) from error


def run_export(
    command: List[str],
    output_path: Path,
    exit_delay: Optional[float],
    colour_profile: Optional[bool] = None,
    export_format: str = "jpeg",
) -> int:
    if os.name != "nt":
        raise OSError("--export is only supported on Windows")

    try:
        from pywinauto import Desktop, mouse
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --export; install project dependencies"
        ) from error

    process = subprocess.Popen(command, env=ndpview_environment())
    window = wait_for_viewer_window(Desktop(backend="win32"))
    viewer_process_id = window.process_id()
    window.maximize()
    window.set_focus()
    rectangle = window.rectangle()
    time.sleep(VIEWER_STARTUP_DELAY)
    if colour_profile is not None:
        prepare_colour_profile(
            window, mouse, rectangle, colour_profile
        )
    window.set_focus()
    click_window_position(mouse, rectangle, EXPORT_FOCUS_POSITION)
    window.type_keys("^e", vk_packet=False)
    print(
        "Ctrl+E sent; confirming export options...",
        file=sys.stderr,
        flush=True,
    )

    time.sleep(EXPORT_DIALOG_DELAY)
    click_export_ok(window, mouse, rectangle)

    save_desktop = Desktop(backend="uia")
    print(
        "Waiting for the Windows Save dialog...",
        file=sys.stderr,
        flush=True,
    )
    save_dialog, file_name = wait_for_export_save_dialog(save_desktop)
    save_dialog_handle = save_dialog.handle
    file_name.set_focus()
    file_name.type_keys(
        "%d" + str(output_path.parent) + "{ENTER}", with_spaces=True
    )
    time.sleep(EXPORT_FOLDER_NAVIGATION_DELAY)
    save_dialog, file_name = wait_for_export_save_dialog(save_desktop)
    select_export_format(save_dialog, export_format)
    file_name.set_edit_text(output_path.name)
    file_name.set_focus()
    file_name.type_keys("{ENTER}")
    wait_for_export_save_dialog_closed(save_desktop, save_dialog_handle)

    if exit_delay is not None:
        wait_for_export_completion(output_path)

    return wait_for_process_exit(process, exit_delay, viewer_process_id)


def write_user_mode_minidump(process_id: int, dump_path: Path) -> None:
    if os.name != "nt":
        raise OSError("--dmp is only supported on Windows")

    import ctypes
    import msvcrt
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    dbghelp = ctypes.WinDLL("Dbghelp.dll", use_last_error=True)
    kernel32.OpenProcess.argtypes = [
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    dbghelp.MiniDumpWriteDump.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    dbghelp.MiniDumpWriteDump.restype = wintypes.BOOL

    process_handle = kernel32.OpenProcess(
        PROCESS_QUERY_INFORMATION | PROCESS_VM_READ,
        False,
        process_id,
    )
    if not process_handle:
        raise ctypes.WinError(ctypes.get_last_error())

    dump_created = False
    try:
        try:
            with dump_path.open("xb") as dump_file:
                dump_created = True
                file_handle = wintypes.HANDLE(
                    msvcrt.get_osfhandle(dump_file.fileno())
                )
                succeeded = dbghelp.MiniDumpWriteDump(
                    process_handle,
                    process_id,
                    file_handle,
                    MINIDUMP_WITH_FULL_MEMORY,
                    None,
                    None,
                    None,
                )
                if not succeeded:
                    raise ctypes.WinError(ctypes.get_last_error())
        except OSError as error:
            if dump_created:
                try:
                    dump_path.unlink()
                except OSError as cleanup_error:
                    raise OSError(
                        f"{error}; could not remove incomplete minidump "
                        f"{dump_path}: {cleanup_error}"
                    ) from cleanup_error
            raise
    finally:
        if not kernel32.CloseHandle(process_handle):
            raise ctypes.WinError(ctypes.get_last_error())


def run_dmp(
    command: List[str],
    dump_path: Path,
    exit_delay: Optional[float],
    colour_profile: Optional[bool] = None,
) -> int:
    if os.name != "nt":
        raise OSError("--dmp is only supported on Windows")

    try:
        from pywinauto import Desktop, mouse
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --dmp; install project dependencies"
        ) from error

    process, window, viewer_process_id = start_viewer(
        command, Desktop(backend="win32")
    )
    if colour_profile is not None:
        prepare_colour_profile(
            window, mouse, window.rectangle(), colour_profile
        )
    write_user_mode_minidump(viewer_process_id, dump_path)
    print(f"Wrote user-mode minidump to {dump_path}")
    return wait_for_process_exit(process, exit_delay, viewer_process_id)


def start_viewer(command: List[str], desktop):
    process = subprocess.Popen(command, env=ndpview_environment())
    window = wait_for_viewer_window(desktop)
    viewer_process_id = window.process_id()
    window.maximize()
    window.set_focus()
    time.sleep(VIEWER_STARTUP_DELAY)
    return process, window, viewer_process_id


def read_image_info(window, image_path: str, allow_partial: bool = False) -> Dict[str, str]:
    return normalize_info_values(
        extract_image_info(window, allow_partial=True) if allow_partial else extract_image_info(window),
        image_path,
    )


def read_image_controls(
    window, mouse, rectangle, reset_gamma: bool = True
) -> Dict[str, Optional[Union[float, bool]]]:
    if reset_gamma:
        click_window_position(mouse, rectangle, CONTROLS_RESET_POSITION)
        time.sleep(INFO_RENDER_DELAY)
    try:
        return extract_image_controls(window)
    except ValueError as error:
        raise OSError(f"could not read Image Controls: {error}") from error


def read_image_controls_with_retry(
    window, mouse, rectangle, reset_gamma: bool = True
) -> Dict[str, Optional[Union[float, bool]]]:
    try:
        return read_image_controls(
            window, mouse, rectangle, reset_gamma=reset_gamma
        )
    except OSError:
        if image_controls_panel_visible(window):
            raise

    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    return read_image_controls(
        window, mouse, rectangle, reset_gamma=reset_gamma
    )


def read_colour_profile_control_with_retry(
    window,
) -> Tuple[Optional[bool], Tuple[float, float], float, float]:
    for attempt in range(CONTROLS_READ_ATTEMPTS):
        try:
            return inspect_colour_profile_control(window)
        except ValueError as error:
            if attempt + 1 == CONTROLS_READ_ATTEMPTS:
                raise OSError(
                    f"could not read Image Controls: {error}"
                ) from error
            time.sleep(INFO_RENDER_DELAY)
    raise RuntimeError("Image Controls retry loop ended unexpectedly")


def prepare_colour_profile(window, mouse, rectangle, requested: bool) -> None:
    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    try:
        current, position, profile_left, profile_y = (
            read_colour_profile_control_with_retry(window)
        )
        if current is None:
            if requested:
                raise OSError(
                    "--colour_profile true requested, but the control is "
                    "disabled"
                )
            return
        if current != requested:
            click_window_position(
                mouse, rectangle, position
            )
            time.sleep(INFO_RENDER_DELAY)
            screenshot = window.capture_as_image().convert("RGB")
            try:
                updated = read_colour_profile_switch(
                    screenshot, profile_left, profile_y
                )
            except ValueError as error:
                raise OSError(
                    f"could not verify Colour Profile state: {error}"
                ) from error
            if updated is None and requested:
                raise OSError(
                    "--colour_profile true requested, but the control is "
                    "disabled"
                )
            if updated is not requested:
                raise OSError(
                    "could not set Colour Profile to "
                    f"{'on' if requested else 'off'}"
                )
    finally:
        if image_controls_panel_visible(window):
            window.set_focus()
            window.type_keys("{I}", vk_packet=False)
            time.sleep(INFO_RENDER_DELAY)


def finish_viewer(process, exit_delay, viewer_process_id) -> int:
    if exit_delay is not None:
        return wait_for_process_exit(process, exit_delay, viewer_process_id)
    return_code = process.poll()
    return 0 if return_code is None else return_code


def run_info(command: List[str], exit_delay: Optional[float], allow_partial: bool = False) -> int:
    if os.name != "nt":
        raise OSError("--info is only supported on Windows")

    try:
        from pywinauto import Desktop
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --info; install project dependencies"
        ) from error

    process, window, viewer_process_id = start_viewer(
        command, Desktop(backend="win32")
    )
    window.type_keys("{F}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    info = (read_image_info(window, command[-1], allow_partial=True)
            if allow_partial else read_image_info(window, command[-1]))
    window.set_focus()
    window.type_keys("{F}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    print(json.dumps(info, ensure_ascii=False))
    return finish_viewer(process, exit_delay, viewer_process_id)


def run_controls(command: List[str], exit_delay: Optional[float]) -> int:
    if os.name != "nt":
        raise OSError("--controls is only supported on Windows")

    try:
        from pywinauto import Desktop, mouse
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --controls; "
            "install project dependencies"
        ) from error

    process, window, viewer_process_id = start_viewer(
        command, Desktop(backend="win32")
    )
    rectangle = window.rectangle()
    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    controls = read_image_controls_with_retry(window, mouse, rectangle)
    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    print(json.dumps(controls, ensure_ascii=False))
    return finish_viewer(process, exit_delay, viewer_process_id)


def run_info_controls(
    command: List[str], exit_delay: Optional[float], allow_partial: bool = False
) -> int:
    if os.name != "nt":
        raise OSError("--info and --controls are only supported on Windows")

    try:
        from pywinauto import Desktop, mouse
    except ImportError as error:
        raise OSError(
            "pywinauto is required for --info and --controls; "
            "install project dependencies"
        ) from error

    process, window, viewer_process_id = start_viewer(
        command, Desktop(backend="win32")
    )
    rectangle = window.rectangle()

    window.type_keys("{F}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    info = (read_image_info(window, command[-1], allow_partial=True)
            if allow_partial else read_image_info(window, command[-1]))

    window.set_focus()
    window.type_keys("{F}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)
    controls = read_image_controls_with_retry(window, mouse, rectangle)

    window.set_focus()
    window.type_keys("{I}", vk_packet=False)
    time.sleep(INFO_RENDER_DELAY)

    print(json.dumps({"info": info, "controls": controls}, ensure_ascii=False))
    return finish_viewer(process, exit_delay, viewer_process_id)


def run_with_delayed_exit(command: List[str], delay: float) -> int:
    return wait_for_process_exit(
        subprocess.Popen(command, env=ndpview_environment()), delay
    )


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
        help=(
            "close after the operation; --info and --controls "
            "close automatically"
        ),
    )
    parser.add_argument(
        "--exit-delay",
        type=non_negative_seconds,
        metavar="SECONDS",
        help=(
            "delay before closing with --exit, --info, or --controls "
            "(default: 5 seconds, 0 after info/controls or with --exit "
            "for export/dmp)"
        ),
    )
    parser.add_argument(
        "--settings",
        type=parse_setting,
        metavar="KEY=VALUE",
        help="apply a supported setting, then close the viewer",
    )
    parser.add_argument(
        "--info",
        action="store_true",
        help="print the opened slide's Image Info table as JSON, then close",
    )
    parser.add_argument(
        "--allow-partial-info",
        action="store_true",
        help="allow unrecognized Image Info fields (requires --info)",
    )
    parser.add_argument(
        "--controls",
        action="store_true",
        help=(
            "print Image Controls gamma and Colour Profile state as JSON, "
            "then close"
        ),
    )
    parser.add_argument(
        "--export",
        type=Path,
        metavar="PATH",
        help="export the opened slide to PATH",
    )
    parser.add_argument(
        "--format",
        type=str.lower,
        choices=tuple(EXPORT_FORMATS),
        help="export format (jpeg, tiff, or bmp; default: jpeg; requires --export)",
    )
    parser.add_argument(
        "--dmp",
        type=Path,
        metavar="PATH",
        help="write a user-mode minidump of the opened viewer process",
    )
    parser.add_argument(
        "--colour_profile",
        type=parse_boolean,
        metavar="TRUE|FALSE",
        help=(
            "set the Image Controls Colour Profile state before exporting "
            "(requires --export)"
        ),
    )
    parser.add_argument(
        "file",
        nargs="?",
        type=ndpi_file,
        help="optional NDPI file to open",
    )
    args = parser.parse_args()

    if args.exit_delay is not None and not (
        args.exit or args.info or args.controls
    ):
        parser.error("--exit-delay requires --exit, --info, or --controls")
    if args.settings is not None and args.file is not None:
        parser.error("--settings cannot be used with an NDPI file")
    if args.settings is not None and args.exit:
        parser.error("--settings closes the viewer automatically; omit --exit")
    if args.info and args.settings is not None:
        parser.error("--info cannot be combined with --settings")
    if args.info and args.export is not None:
        parser.error("--info cannot be combined with --export")
    if args.info and args.dmp is not None:
        parser.error("--info cannot be combined with --dmp")
    if args.info and args.file is None:
        parser.error("--info requires an NDPI file")
    if args.allow_partial_info and not args.info:
        parser.error("--allow-partial-info requires --info")
    if args.controls and args.settings is not None:
        parser.error("--controls cannot be combined with --settings")
    if args.controls and args.export is not None:
        parser.error("--controls cannot be combined with --export")
    if args.controls and args.dmp is not None:
        parser.error("--controls cannot be combined with --dmp")
    if args.controls and args.file is None:
        parser.error("--controls requires an NDPI file")
    if args.export is not None and args.settings is not None:
        parser.error("--export cannot be combined with --settings")
    if args.dmp is not None and args.settings is not None:
        parser.error("--dmp cannot be combined with --settings")
    if args.export is not None and args.file is None:
        parser.error("--export requires an NDPI file")
    if args.format is not None and args.export is None:
        parser.error("--format requires --export")
    if args.dmp is not None and args.file is None:
        parser.error("--dmp requires an NDPI file")
    if args.dmp is not None and args.export is not None:
        parser.error("--dmp cannot be combined with --export")
    if (
        args.colour_profile is not None
        and args.export is None
        and args.dmp is None
    ):
        parser.error("--colour_profile requires --export or --dmp")

    export_path = None
    if args.export is not None:
        export_path = args.export.expanduser().resolve()
        export_format = args.format or "jpeg"
        extensions = EXPORT_FORMATS[export_format][1]
        if export_path.suffix.lower() not in extensions:
            parser.error(
                f"--export path for {export_format} must have one of: "
                + ", ".join(extensions)
            )
        if not export_path.parent.is_dir():
            parser.error(
                f"--export directory does not exist: {export_path.parent}"
            )
        if export_path.exists():
            parser.error(f"--export target already exists: {export_path}")

    dump_path = None
    if args.dmp is not None:
        dump_path = args.dmp.expanduser().resolve()
        if dump_path.suffix.lower() != ".dmp":
            parser.error("--dmp path must have a .dmp extension")
        if not dump_path.parent.is_dir():
            parser.error(f"--dmp directory does not exist: {dump_path.parent}")
        if dump_path.exists():
            parser.error(f"--dmp target already exists: {dump_path}")

    command = [args.ndpview]
    if args.file is not None:
        command.append(str(args.file))

    try:
        if args.settings is not None:
            return run_settings(command, args.settings)
        if args.info and args.controls:
            exit_delay = (
                args.exit_delay if args.exit_delay is not None else 0.0
            )
            if args.allow_partial_info:
                return run_info_controls(command, exit_delay, allow_partial=True)
            return run_info_controls(command, exit_delay)
        if args.info:
            exit_delay = (
                args.exit_delay if args.exit_delay is not None else 0.0
            )
            if args.allow_partial_info:
                return run_info(command, exit_delay, allow_partial=True)
            return run_info(command, exit_delay)
        if args.controls:
            exit_delay = (
                args.exit_delay if args.exit_delay is not None else 0.0
            )
            return run_controls(command, exit_delay)
        if dump_path is not None:
            exit_delay = None
            if args.exit:
                exit_delay = (
                    args.exit_delay
                    if args.exit_delay is not None
                    else 0.0
                )
            return run_dmp(
                command, dump_path, exit_delay, args.colour_profile
            )
        if export_path is not None:
            exit_delay = None
            if args.exit:
                exit_delay = (
                    args.exit_delay
                    if args.exit_delay is not None
                    else 0.0
                )
            return run_export(
                command, export_path, exit_delay, args.colour_profile,
                export_format,
            )
        if args.exit:
            delay = args.exit_delay if args.exit_delay is not None else 5.0
            return run_with_delayed_exit(command, delay)
        return subprocess.run(
            command, check=False, env=ndpview_environment()
        ).returncode
    except TimeoutError as error:
        parser.error(str(error))
    except OSError as error:
        parser.error(f"could not launch NDP.view2: {error}")


if __name__ == "__main__":
    raise SystemExit(main())
