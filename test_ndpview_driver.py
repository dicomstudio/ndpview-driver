import os
import subprocess
import sys
import tempfile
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

if __name__ == "__main__":
    unittest.main()
