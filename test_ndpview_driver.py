import os
import subprocess
import sys
import tempfile
import types
import unittest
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
                with patch.object(
                    sys,
                    "argv",
                    ["ndpview-driver", "--ndpview", "viewer.exe", "--exit"],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)

        self.assertEqual(popen.call_args.args, (["viewer.exe"],))
        self.assertEqual(
            process.wait.call_args_list,
            [call(timeout=5.0), call()],
        )
        close_window.assert_called_once_with(process.pid)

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
        app = MagicMock()
        app.connect.return_value = app
        app.top_window.return_value = window
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Application = MagicMock(return_value=app)
        pywinauto.mouse = MagicMock()

        with patch.dict(sys.modules, {"pywinauto": pywinauto}):
            with patch("ndpview_driver.os.name", "nt"):
                with patch(
                    "ndpview_driver.subprocess.Popen", return_value=process
                ) as popen:
                    with patch(
                        "ndpview_driver.request_window_close"
                    ) as close_window:
                        with patch("ndpview_driver.time.sleep"):
                            self.assertEqual(
                                ndpview_driver.run_settings(
                                    ["viewer.exe"], ("language", "english")
                                ),
                                0,
                            )

        popen.assert_called_once_with(["viewer.exe"])
        window.maximize.assert_called_once_with()
        window.set_focus.assert_called_once_with()
        window.rectangle.assert_called_once_with()
        window.type_keys.assert_called_once_with("p")
        self.assertEqual(
            pywinauto.mouse.click.call_args_list,
            [call(coords=(245, 507)), call(coords=(617, 306))],
        )
        close_window.assert_called_once_with(process.pid)
        process.wait.assert_called_once_with()
        pywinauto.Application.assert_called_once_with(backend="win32")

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
