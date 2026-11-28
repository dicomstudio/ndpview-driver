import ctypes
import os
import subprocess
import sys
import tempfile
import types
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest.mock import MagicMock, call, patch

import ndpview_driver


class TestDriverOptions(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.slide = Path(self.temp_dir.name) / "slide.ndpi"
        self.slide.touch()

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    @patch("ndpview_driver.subprocess.run")
    def test_launches_viewer_without_slide(self, run: MagicMock) -> None:
        run.return_value.returncode = 0

        with patch.object(sys, "argv", ["ndpview-driver", "--ndpview", "viewer.exe"]):
            self.assertEqual(ndpview_driver.main(), 0)

        self.assertEqual(run.call_args.args, (["viewer.exe"],))

    @patch("ndpview_driver.subprocess.run")
    def test_relative_slide_path_is_passed_as_absolute(self, run: MagicMock) -> None:
        run.return_value.returncode = 0

        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch.object(
                sys,
                "argv",
                ["ndpview-driver", "--ndpview", "viewer.exe", "slide.ndpi"],
            ):
                self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        self.assertEqual(
            run.call_args.args,
            (["viewer.exe", str(self.slide.resolve())],),
        )

    def test_exit_requests_window_close_after_default_delay(self) -> None:
        process = MagicMock()
        process.pid = 1234
        process.wait.side_effect = [
            subprocess.TimeoutExpired("viewer.exe", 5.0),
            0,
        ]

        with patch("ndpview_driver.subprocess.Popen", return_value=process) as popen:
            with patch("ndpview_driver.request_window_close") as close_window:
                with patch(
                    "ndpview_driver.wait_for_windows_process_exit"
                ) as wait_viewer:
                    with patch.object(
                        sys,
                        "argv",
                        [
                            "ndpview-driver",
                            "--ndpview",
                            "viewer.exe",
                            "--exit",
                        ],
                    ):
                        self.assertEqual(ndpview_driver.main(), 0)

        self.assertEqual(popen.call_args.args, (["viewer.exe"],))
        self.assertEqual(
            process.wait.call_args_list,
            [
                call(timeout=5.0),
                call(timeout=ndpview_driver.WINDOW_CLOSE_TIMEOUT),
            ],
        )
        close_window.assert_called_once_with(process.pid)
        wait_viewer.assert_called_once_with(
            process.pid, ndpview_driver.WINDOW_CLOSE_TIMEOUT
        )

    def test_request_window_close_posts_wm_close(self) -> None:
        user32 = MagicMock()
        user32.EnumWindows.side_effect = (
            lambda callback, _parameter: callback(5678, 0)
        )
        user32.IsWindowVisible.return_value = True

        def set_process_id(_window, process_id_pointer):
            ctypes.cast(
                process_id_pointer, ctypes.POINTER(wintypes.DWORD)
            ).contents.value = 1234
            return 1

        user32.GetWindowThreadProcessId.side_effect = set_process_id
        user32.PostMessageW.return_value = True

        with patch("ctypes.WinDLL", return_value=user32):
            with patch("ndpview_driver.os.name", "nt"):
                self.assertTrue(ndpview_driver.request_window_close(1234))

        self.assertEqual(
            user32.PostMessageW.call_args.args[1:],
            (ndpview_driver.WM_CLOSE, 0, 0),
        )

    def test_window_close_succeeds_when_viewer_process_has_exited(self) -> None:
        user32 = MagicMock()
        user32.EnumWindows.return_value = True
        kernel32 = MagicMock()
        kernel32.OpenProcess.return_value = 5678
        kernel32.WaitForSingleObject.return_value = 0

        with patch("ctypes.WinDLL", side_effect=[user32, kernel32]):
            with patch("ndpview_driver.os.name", "nt"):
                self.assertFalse(ndpview_driver.request_window_close(1234))

        kernel32.CloseHandle.assert_called_once_with(5678)

    def test_window_close_reports_running_process_without_visible_window(self) -> None:
        user32 = MagicMock()
        user32.EnumWindows.return_value = True
        kernel32 = MagicMock()
        kernel32.OpenProcess.return_value = 5678
        kernel32.WaitForSingleObject.return_value = 258

        with patch("ctypes.WinDLL", side_effect=[user32, kernel32]):
            with patch("ndpview_driver.os.name", "nt"):
                with self.assertRaisesRegex(
                    OSError, "running but has no visible window"
                ):
                    ndpview_driver.request_window_close(1234)

        kernel32.CloseHandle.assert_called_once_with(5678)

    def test_settings_option_routes_to_workflow(self) -> None:
        with patch("ndpview_driver.run_settings", return_value=0) as settings:
            with patch.object(
                sys,
                "argv",
                [
                    "ndpview-driver",
                    "--ndpview",
                    "viewer.exe",
                    "--settings",
                    "language=english",
                ],
            ):
                self.assertEqual(ndpview_driver.main(), 0)

        settings.assert_called_once_with(
            ["viewer.exe"], ("language", "english")
        )

    def test_export_option_resolves_output_and_passes_slide(self) -> None:
        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch("ndpview_driver.run_export", return_value=0) as export:
                with patch.object(
                    sys,
                    "argv",
                    [
                        "ndpview-driver",
                        "--ndpview",
                        "viewer.exe",
                        "--export",
                        "export.jpg",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        export.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())],
            Path(self.temp_dir.name) / "export.jpg",
            None,
        )

    def test_export_workflow_saves_and_leaves_viewer_open(self) -> None:
        process = MagicMock()
        process.pid = 1234
        process.wait.return_value = 0
        window = MagicMock()
        rectangle = MagicMock()
        rectangle.left = 10
        rectangle.top = 20
        rectangle.width.return_value = 1536
        rectangle.height.return_value = 934
        window.rectangle.return_value = rectangle
        window.process_id.return_value = 1234
        viewer_desktop = MagicMock()
        viewer_desktop.window.return_value = window

        save_dialog_wrapper = MagicMock()
        save_dialog_wrapper.handle = 5678
        save_dialog_wrapper.is_visible.return_value = False
        save_dialog = save_dialog_wrapper
        file_name = MagicMock()
        save_button = MagicMock()
        cancel_button = MagicMock()
        controls = {
            "1001": file_name,
            "1": save_button,
            "2": cancel_button,
        }
        control_types = {
            "1001": "Edit",
            "1": "Button",
            "2": "Button",
        }
        for control_id, control in controls.items():
            control.element_info.automation_id = control_id
        dialog_open = [True]
        save_dialog.descendants.side_effect = lambda **kwargs: [
            control
            for control_id, control in controls.items()
            if control_types[control_id] == kwargs["control_type"]
        ] if dialog_open[0] else []

        def enter_filename(keys, **_kwargs):
            if keys == "{ENTER}":
                dialog_open[0] = False

        file_name.type_keys.side_effect = enter_filename
        save_desktop = MagicMock()
        save_desktop.windows.side_effect = [
            [save_dialog_wrapper],
            [save_dialog_wrapper],
            [save_dialog_wrapper],
        ]
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(
            side_effect=[viewer_desktop, save_desktop]
        )
        pywinauto.mouse = MagicMock()
        output_path = Path(self.temp_dir.name) / "export.jpg"

        with patch.dict(
            sys.modules, {"pywinauto": pywinauto}
        ), patch("ndpview_driver.wait_for_export_completion") as wait_export:
            with patch("ndpview_driver.os.name", "nt"):
                with patch(
                    "ndpview_driver.subprocess.Popen", return_value=process
                ) as popen:
                    with patch(
                        "ndpview_driver.request_window_close"
                    ) as close_window:
                        with patch("ndpview_driver.time.sleep"):
                            self.assertEqual(
                                ndpview_driver.run_export(
                                    ["viewer.exe", str(self.slide)],
                                    output_path,
                                    None,
                                ),
                                0,
                            )

        popen.assert_called_once_with(["viewer.exe", str(self.slide)])
        wait_export.assert_not_called()
        window.maximize.assert_called_once_with()
        window.set_focus.assert_called_once_with()
        viewer_desktop.window.assert_called_once_with(title="NDP.view 2")
        window.wait.assert_called_once_with(
            "exists visible enabled ready",
            timeout=ndpview_driver.SETTINGS_TIMEOUT,
        )
        window.rectangle.assert_called_once_with()
        window.type_keys.assert_called_once_with("^e")
        pywinauto.mouse.click.assert_called_once_with(coords=(724, 446))
        self.assertEqual(
            pywinauto.Desktop.call_args_list,
            [call(backend="win32"), call(backend="uia")],
        )
        self.assertEqual(
            save_desktop.windows.call_args_list,
            [call(), call(), call()],
        )
        self.assertEqual(
            file_name.type_keys.call_args_list,
            [
                call(
                    "%d" + str(output_path.parent) + "{ENTER}",
                    with_spaces=True,
                ),
                call("{ENTER}"),
            ],
        )
        file_name.set_edit_text.assert_called_once_with(output_path.name)
        self.assertEqual(
            file_name.set_focus.call_args_list, [call(), call()]
        )
        save_button.set_focus.assert_not_called()
        save_button.type_keys.assert_not_called()
        process.wait.assert_called_once_with()
        close_window.assert_not_called()

    def test_save_dialog_is_found_by_language_independent_control_ids(self) -> None:
        def make_dialog(handle, present_ids):
            dialog_wrapper = MagicMock()
            dialog_wrapper.handle = handle
            controls = {
                control_id: MagicMock()
                for control_id in ("1001", "1", "2")
            }
            control_types = {
                "1001": "Edit",
                "1": "Button",
                "2": "Button",
            }
            for control_id, control in controls.items():
                control.element_info.automation_id = control_id
            dialog_wrapper.descendants.side_effect = lambda **kwargs: [
                controls[control_id]
                for control_id in present_ids
                if control_types[control_id] == kwargs["control_type"]
            ]
            return dialog_wrapper, controls

        unrelated_wrapper, _ = make_dialog(100, {"1001", "1"})
        save_wrapper, save_controls = make_dialog(
            200, {"1001", "1", "2"}
        )
        desktop = MagicMock()
        desktop.windows.return_value = [unrelated_wrapper, save_wrapper]

        dialog, file_name = (
            ndpview_driver.wait_for_export_save_dialog(desktop)
        )

        self.assertIs(dialog, save_wrapper)
        self.assertIs(file_name, save_controls["1001"])
        self.assertEqual(
            desktop.windows.call_args_list, [call()]
        )

    def test_wait_for_export_completion_requires_stable_nonempty_file(self) -> None:
        output_path = Path(self.temp_dir.name) / "export.jpg"
        output_path.write_bytes(b"jpeg")

        with patch(
            "ndpview_driver.time.monotonic",
            side_effect=[
                0.0,
                0.0,
                ndpview_driver.EXPORT_STABLE_DURATION + 0.1,
            ],
        ):
            with patch("ndpview_driver.time.sleep") as sleep:
                ndpview_driver.wait_for_export_completion(output_path)

        sleep.assert_called_once_with(ndpview_driver.EXPORT_POLL_INTERVAL)

    def test_wait_for_export_completion_times_out_without_output(self) -> None:
        output_path = Path(self.temp_dir.name) / "missing.jpg"

        with patch(
            "ndpview_driver.time.monotonic",
            side_effect=[
                0.0,
                0.0,
                ndpview_driver.EXPORT_COMPLETION_TIMEOUT,
            ],
        ):
            with patch("ndpview_driver.time.sleep"):
                with self.assertRaisesRegex(
                    TimeoutError, "export did not finish"
                ):
                    ndpview_driver.wait_for_export_completion(output_path)

    def test_export_option_passes_exit_delay_when_requested(self) -> None:
        output_path = Path(self.temp_dir.name) / "export.jpg"
        with patch("ndpview_driver.run_export", return_value=0) as export:
            with patch.object(
                sys,
                "argv",
                [
                    "ndpview-driver",
                    "--ndpview",
                    "viewer.exe",
                    "--export",
                    str(output_path),
                    "--exit",
                    "slide.ndpi",
                ],
            ):
                original_cwd = Path.cwd()
                os.chdir(self.temp_dir.name)
                try:
                    self.assertEqual(ndpview_driver.main(), 0)
                finally:
                    os.chdir(original_cwd)

        export.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())], output_path, 0.0
        )

    def test_export_option_honors_explicit_exit_delay(self) -> None:
        output_path = Path(self.temp_dir.name) / "export.jpg"
        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch("ndpview_driver.run_export", return_value=0) as export:
                with patch.object(
                    sys,
                    "argv",
                    [
                        "ndpview-driver",
                        "--export",
                        str(output_path),
                        "--exit",
                        "--exit-delay",
                        "2",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        export.assert_called_once_with(
            [
                ndpview_driver.DEFAULT_NDPVIEW,
                str(self.slide.resolve()),
            ],
            output_path,
            2.0,
        )

    def test_export_requires_slide_and_unused_output_path(self) -> None:
        with patch.object(
            sys,
            "argv",
            ["ndpview-driver", "--export", "export.jpg"],
        ):
            with self.assertRaises(SystemExit) as missing_slide:
                ndpview_driver.main()
        self.assertEqual(missing_slide.exception.code, 2)

        output_path = Path(self.temp_dir.name) / "existing.jpg"
        output_path.touch()
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--export",
                str(output_path),
                "slide.ndpi",
            ],
        ):
            original_cwd = Path.cwd()
            os.chdir(self.temp_dir.name)
            try:
                with self.assertRaises(SystemExit) as existing_target:
                    ndpview_driver.main()
            finally:
                os.chdir(original_cwd)
        self.assertEqual(existing_target.exception.code, 2)

    def test_settings_workflow_selects_language_and_exits(self) -> None:
        process = MagicMock()
        process.pid = 1234
        process.wait.return_value = 0
        window = MagicMock()
        rectangle = MagicMock()
        rectangle.left = 10
        rectangle.top = 20
        rectangle.width.return_value = 1536
        rectangle.height.return_value = 934
        window.rectangle.return_value = rectangle
        window.process_id.return_value = 1234
        viewer_desktop = MagicMock()
        viewer_desktop.window.return_value = window
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(return_value=viewer_desktop)
        pywinauto.mouse = MagicMock()

        with patch.dict(sys.modules, {"pywinauto": pywinauto}):
            with patch("ndpview_driver.os.name", "nt"):
                with patch(
                    "ndpview_driver.subprocess.Popen", return_value=process
                ) as popen:
                    with patch(
                        "ndpview_driver.request_window_close"
                    ) as close_window:
                        with patch(
                            "ndpview_driver.wait_for_windows_process_exit"
                        ) as wait_viewer:
                            process.wait.side_effect = [
                                subprocess.TimeoutExpired("viewer.exe", 0.0),
                                0,
                            ]
                            with patch("ndpview_driver.time.sleep"):
                                self.assertEqual(
                                    ndpview_driver.run_settings(
                                        ["viewer.exe"],
                                        ("language", "english"),
                                    ),
                                    0,
                                )

        popen.assert_called_once_with(["viewer.exe"])
        window.maximize.assert_called_once_with()
        window.set_focus.assert_called_once_with()
        viewer_desktop.window.assert_called_once_with(title="NDP.view 2")
        window.rectangle.assert_called_once_with()
        window.type_keys.assert_called_once_with("p")
        self.assertEqual(
            pywinauto.mouse.click.call_args_list,
            [call(coords=(245, 507)), call(coords=(617, 306))],
        )
        close_window.assert_called_once_with(process.pid)
        wait_viewer.assert_called_once_with(
            process.pid, ndpview_driver.WINDOW_CLOSE_TIMEOUT
        )
        self.assertEqual(
            process.wait.call_args_list,
            [
                call(timeout=0.0),
                call(timeout=ndpview_driver.WINDOW_CLOSE_TIMEOUT),
            ],
        )
        pywinauto.Desktop.assert_called_once_with(backend="win32")

    def test_settings_rejects_unsupported_language(self) -> None:
        with patch.object(
            sys,
            "argv",
            ["ndpview-driver", "--settings", "language=french"],
        ):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()

        self.assertEqual(error.exception.code, 2)

if __name__ == "__main__":
    unittest.main()
