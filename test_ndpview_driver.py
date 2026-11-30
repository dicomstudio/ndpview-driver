import argparse
import ctypes
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from ctypes import wintypes
from io import StringIO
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

    def assert_c_locale_environment(self, invocation) -> None:
        environment = invocation.kwargs["env"]
        self.assertEqual(environment["LANG"], "C")
        self.assertEqual(environment["LC_NUMERIC"], "C")

    def test_ndpview_environment_preserves_other_variables(self) -> None:
        with patch.dict(
            os.environ,
            {"LANG": "fr_FR", "LC_NUMERIC": "fr_FR", "KEEP_ME": "value"},
        ):
            environment = ndpview_driver.ndpview_environment()

            self.assertEqual(environment["LANG"], "C")
            self.assertEqual(environment["LC_NUMERIC"], "C")
            self.assertEqual(environment["KEEP_ME"], "value")
            self.assertEqual(os.environ["LANG"], "fr_FR")
            self.assertEqual(os.environ["LC_NUMERIC"], "fr_FR")

    @patch("ndpview_driver.subprocess.run")
    def test_launches_viewer_without_slide(self, run: MagicMock) -> None:
        run.return_value.returncode = 0

        with patch.object(sys, "argv", ["ndpview-driver", "--ndpview", "viewer.exe"]):
            self.assertEqual(ndpview_driver.main(), 0)

        self.assertEqual(run.call_args.args, (["viewer.exe"],))
        self.assert_c_locale_environment(run.call_args)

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
        self.assert_c_locale_environment(run.call_args)

    def test_info_option_routes_slide_and_implicitly_exits(self) -> None:
        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch("ndpview_driver.run_info", return_value=0) as info:
                with patch.object(
                    sys,
                    "argv",
                    [
                        "ndpview-driver",
                        "--ndpview",
                        "viewer.exe",
                        "--info",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        info.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())], 0.0
        )

    def test_info_option_accepts_exit_delay_without_exit_flag(self) -> None:
        with patch("ndpview_driver.run_info", return_value=0) as info:
            with patch.object(
                sys,
                "argv",
                [
                    "ndpview-driver",
                    "--ndpview",
                    "viewer.exe",
                    "--info",
                    "--exit-delay",
                    "3",
                    str(self.slide),
                ],
            ):
                self.assertEqual(ndpview_driver.main(), 0)

        info.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())], 3.0
        )

    def test_info_requires_slide(self) -> None:
        with patch.object(sys, "argv", ["ndpview-driver", "--info"]):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()

        self.assertEqual(error.exception.code, 2)

    def test_controls_option_routes_slide_and_implicitly_exits(self) -> None:
        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch(
                "ndpview_driver.run_controls", return_value=0
            ) as controls:
                with patch.object(
                    sys,
                    "argv",
                    [
                        "ndpview-driver",
                        "--ndpview",
                        "viewer.exe",
                        "--controls",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        controls.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())], 0.0
        )

    def test_controls_option_accepts_exit_delay_without_exit_flag(self) -> None:
        with patch("ndpview_driver.run_controls", return_value=0) as controls:
            with patch.object(
                sys,
                "argv",
                [
                    "ndpview-driver",
                    "--controls",
                    "--exit-delay",
                    "3",
                    str(self.slide),
                ],
            ):
                self.assertEqual(ndpview_driver.main(), 0)

        controls.assert_called_once_with(
            [ndpview_driver.DEFAULT_NDPVIEW, str(self.slide.resolve())], 3.0
        )

    def test_controls_requires_slide(self) -> None:
        with patch.object(sys, "argv", ["ndpview-driver", "--controls"]):
            with self.assertRaises(SystemExit) as missing_slide:
                ndpview_driver.main()
        self.assertEqual(missing_slide.exception.code, 2)

    def test_colour_profile_boolean_option_routes_to_export(self) -> None:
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
                        "--colour_profile",
                        "false",
                        "--export",
                        "export.jpg",
                        "--exit",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        export.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())],
            Path(self.temp_dir.name) / "export.jpg",
            0.0,
            False,
            "jpeg",
        )

    def test_colour_profile_boolean_parser_is_case_insensitive(self) -> None:
        self.assertTrue(ndpview_driver.parse_boolean(" TRUE "))
        self.assertFalse(ndpview_driver.parse_boolean("false"))
        with self.assertRaises(argparse.ArgumentTypeError):
            ndpview_driver.parse_boolean("enabled")

    def test_colour_profile_requires_export_or_dmp(self) -> None:
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--colour_profile",
                "false",
                str(self.slide),
            ],
        ):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()

        self.assertEqual(error.exception.code, 2)

    def test_colour_profile_rejects_non_boolean_value(self) -> None:
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--colour_profile",
                "maybe",
                "--export",
                "export.jpg",
                str(self.slide),
            ],
        ):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()

        self.assertEqual(error.exception.code, 2)

    def test_info_controls_options_route_to_combined_workflow(self) -> None:
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--controls",
                "--info",
                str(self.slide),
            ],
        ):
            with patch(
                "ndpview_driver.run_info_controls", return_value=0
            ) as combined:
                self.assertEqual(ndpview_driver.main(), 0)

        combined.assert_called_once_with(
            [ndpview_driver.DEFAULT_NDPVIEW, str(self.slide.resolve())],
            0.0,
        )

    def test_info_controls_honors_explicit_exit_delay(self) -> None:
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--info",
                "--controls",
                "--exit-delay",
                "2",
                str(self.slide),
            ],
        ):
            with patch(
                "ndpview_driver.run_info_controls", return_value=0
            ) as combined:
                self.assertEqual(ndpview_driver.main(), 0)

        combined.assert_called_once_with(
            [ndpview_driver.DEFAULT_NDPVIEW, str(self.slide.resolve())],
            2.0,
        )

    def test_exit_delay_still_requires_exit_outside_info(self) -> None:
        with patch.object(
            sys, "argv", ["ndpview-driver", "--exit-delay", "1"]
        ):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()

        self.assertEqual(error.exception.code, 2)

    def test_read_colour_profile_switch_detects_on_off_and_disabled(self) -> None:
        from PIL import Image

        label_left = 418.0
        label_y = 260.0
        disabled = Image.new("RGB", (1000, 800), (16, 16, 16))
        off = disabled.copy()
        for x in range(393, 399):
            for y in range(257, 263):
                off.putpixel((x, y), (255, 255, 255))
        on = disabled.copy()
        for x in range(404, 410):
            for y in range(257, 263):
                on.putpixel((x, y), (255, 255, 255))

        self.assertFalse(
            ndpview_driver.read_colour_profile_switch(
                off, label_left, label_y
            )
        )
        self.assertTrue(
            ndpview_driver.read_colour_profile_switch(
                on, label_left, label_y
            )
        )
        self.assertIsNone(
            ndpview_driver.read_colour_profile_switch(
                disabled, label_left, label_y
            )
        )

    def test_controls_panel_visibility_uses_its_dark_visual_region(self) -> None:
        from PIL import Image

        screenshot = Image.new("RGB", (1000, 800), (255, 255, 255))
        window = MagicMock()
        window.capture_as_image.return_value = screenshot
        self.assertFalse(ndpview_driver.image_controls_panel_visible(window))

        left, top, right, bottom = ndpview_driver.CONTROLS_PANEL_REGION
        for x in range(round(1000 * left), round(1000 * right)):
            for y in range(round(800 * top), round(800 * bottom)):
                screenshot.putpixel((x, y), (45, 45, 45))

        self.assertTrue(ndpview_driver.image_controls_panel_visible(window))

    def test_extract_image_controls_returns_only_gamma_and_profile(self) -> None:
        from PIL import Image

        screenshot = Image.new("RGB", (1000, 800), (16, 16, 16))
        for x in range(404, 410):
            for y in range(257, 263):
                screenshot.putpixel((x, y), (255, 255, 255))
        window = MagicMock()
        window.capture_as_image.return_value = screenshot

        controls = ndpview_driver.extract_image_controls(window)

        self.assertEqual(
            controls,
            {"Default gamma": 1.0, "Colour profile": True},
        )

    def test_prepare_colour_profile_sets_requested_state_and_closes_panel(
        self,
    ) -> None:
        for current, requested in (
            (True, False),
            (False, True),
            (False, False),
        ):
            with self.subTest(current=current, requested=requested):
                window = MagicMock()
                events = []
                window.set_focus.side_effect = lambda: events.append("focus")
                window.type_keys.side_effect = (
                    lambda key, **_kwargs: events.append(("key", key))
                )
                current_controls = {
                    "Colour profile": current,
                }

                def read_controls(_window):
                    events.append("read")
                    return current_controls["Colour profile"], (
                        0.4,
                        0.3,
                    ), 500.0, 300.0

                def click_switch(*_args):
                    events.append("click")

                def verify_switch(_image, _label_left, _label_y):
                    events.append("verify")
                    return requested

                with patch(
                    "ndpview_driver.read_colour_profile_control_with_retry",
                    side_effect=read_controls,
                ) as read, patch(
                    "ndpview_driver.read_colour_profile_switch",
                    side_effect=verify_switch,
                ), patch(
                    "ndpview_driver.click_window_position",
                    side_effect=click_switch,
                ) as click, patch("ndpview_driver.time.sleep"):
                    with patch(
                        "ndpview_driver.image_controls_panel_visible",
                        return_value=True,
                    ):
                        ndpview_driver.prepare_colour_profile(
                            window, "mouse", "rectangle", requested
                        )

                read.assert_called_once_with(window)
                if current != requested:
                    click.assert_called_once_with(
                        "mouse", "rectangle", (0.4, 0.3)
                    )
                    self.assertEqual(events[3:5], ["click", "verify"])
                else:
                    click.assert_not_called()
                    self.assertNotIn("verify", events)
                self.assertEqual(
                    events[-2:],
                    ["focus", ("key", "{I}")],
                )
                self.assertEqual(
                    window.type_keys.call_args_list,
                    [
                        call("{I}", vk_packet=False),
                        call("{I}", vk_packet=False),
                    ],
                )

    def test_prepare_colour_profile_allows_disabled_false_but_rejects_true(
        self,
    ) -> None:
        for requested in (False, True):
            with self.subTest(requested=requested):
                window = MagicMock()
                with patch(
                    "ndpview_driver.read_colour_profile_control_with_retry",
                    return_value=(None, (0.4, 0.3), 500.0, 300.0),
                ), patch("ndpview_driver.time.sleep"):
                    with patch(
                        "ndpview_driver.image_controls_panel_visible",
                        return_value=True,
                    ):
                        if requested:
                            with self.assertRaisesRegex(
                                OSError, "control is disabled"
                            ):
                                ndpview_driver.prepare_colour_profile(
                                    window,
                                    "mouse",
                                    "rectangle",
                                    requested,
                                )
                        else:
                            ndpview_driver.prepare_colour_profile(
                                window,
                                "mouse",
                                "rectangle",
                                requested,
                            )

                self.assertEqual(
                    window.type_keys.call_args_list,
                    [
                        call("{I}", vk_packet=False),
                        call("{I}", vk_packet=False),
                    ],
                )

    def test_colour_profile_read_retries_without_toggling_panel(self) -> None:
        window = MagicMock()
        result = (False, (0.4, 0.3), 500.0, 300.0)
        with patch(
            "ndpview_driver.inspect_colour_profile_control",
            side_effect=[
                ValueError("panel is still rendering"),
                ValueError("panel is still rendering"),
                result,
            ],
        ) as inspect, patch("ndpview_driver.time.sleep") as sleep:
            self.assertEqual(
                ndpview_driver.read_colour_profile_control_with_retry(window),
                result,
            )

        self.assertEqual(inspect.call_count, 3)
        self.assertEqual(
            sleep.call_args_list,
            [
                call(ndpview_driver.INFO_RENDER_DELAY),
                call(ndpview_driver.INFO_RENDER_DELAY),
            ],
        )

    def test_colour_profile_read_reports_persistent_ocr_failure(self) -> None:
        window = MagicMock()
        with patch(
            "ndpview_driver.inspect_colour_profile_control",
            side_effect=ValueError("could not recognize Colour Profile"),
        ) as inspect, patch("ndpview_driver.time.sleep"):
            with self.assertRaisesRegex(
                OSError, "could not read Image Controls"
            ):
                ndpview_driver.read_colour_profile_control_with_retry(window)

        self.assertEqual(
            inspect.call_count, ndpview_driver.CONTROLS_READ_ATTEMPTS
        )

    def test_parse_info_ocr_lines_pairs_columns_and_inline_values(self) -> None:
        lines = [
            (10.0, 10.0, 80.0, ["Reference"]),
            (10.0, 185.0, 300.0, ["Subject", "ID#0380002", "EM"]),
            (28.0, 10.0, 70.0, ["Files", "ize"]),
            (28.0, 185.0, 245.0, ["72.3", "Mo"]),
            (46.0, 10.0, 120.0, ["Focusing", "available"]),
            (46.0, 185.0, 210.0, ["No"]),
            (64.0, 10.0, 180.0, ["Creation", "date", "13/08/2024"]),
            (82.0, 10.0, 80.0, ["Image", "Info"]),
        ]

        self.assertEqual(
            ndpview_driver.parse_info_ocr_lines(lines),
            {
                "Reference": "Subject ID#0380002 EM",
                "Filesize": "72.3 Mo",
                "Focusing available": "No",
                "Creation date": "13/08/2024",
            },
        )

    def test_normalize_info_values_corrects_observed_ocr_errors(self) -> None:
        info = {
            "Filename": "sma112.ndpi",
            "Reference": "subject ID#0380002 EM",
            "Image size": "14336 Pixels x 32256 Pixels",
            "Source lens": "40 X",
            "Scanner model": "Nanozoomer S60 (C13210)",
            "Colour profile": "C13210 Ml 00 default",
            "Creation date": "13/08/2024 20: 17:20",
            "Focusing time": "1 m 23 s",
            "Scanning time": "18 s",
            "Writing time": "os",
            "Total time": "lm 41 s",
        }

        self.assertEqual(
            ndpview_driver.normalize_info_values(info, "C:/slides/small2.ndpi"),
            {
                "Filename": "C:/slides/small2.ndpi",
                "Reference": "Subject ID#0380002 EM",
                "Image size": "14336 pixels x 32256 pixels",
                "Source lens": "40x",
                "Scanner model": "NanoZoomer S60 (C13210)",
                "Colour profile": "C13210_MI_00 default",
                "Creation date": "13/08/2024 20:17:20",
                "Focusing time": "1 m 23 s",
                "Scanning time": "18 s",
                "Writing time": "0 s",
                "Total time": "1 m 41 s",
            },
        )

    def test_partial_info_requires_core_fields_and_warns_about_others(self) -> None:
        from PIL import Image

        window = MagicMock()
        window.capture_as_image.return_value = Image.new("RGB", (100, 100))
        info = {"Filename": "slide.ndpi", "Image size": "64 Pixels x 64 Pixels",
                "Compression": "JPEG"}
        with patch("ndpview_driver.recognize_info_image", return_value=[]), patch(
            "ndpview_driver.parse_info_ocr_lines", return_value=info
        ):
            with self.assertRaisesRegex(TimeoutError, "Reference"):
                ndpview_driver.extract_image_info(window)
            warning = StringIO()
            with redirect_stderr(warning):
                result = ndpview_driver.extract_image_info(window, allow_partial=True)
            self.assertEqual(result, info)
            self.assertIn("may be absent or OCR may have failed", warning.getvalue())
            self.assertEqual(
                ndpview_driver.normalize_info_values(result, str(self.slide)),
                {"Filename": str(self.slide), "Image size": "64 pixels x 64 pixels",
                 "Compression": "JPEG"},
            )
        with patch("ndpview_driver.recognize_info_image", return_value=[]), patch(
            "ndpview_driver.parse_info_ocr_lines", return_value={}
        ):
            with self.assertRaisesRegex(TimeoutError, "Image size"):
                ndpview_driver.extract_image_info(window, allow_partial=True)

    def test_partial_info_option_routes_to_combined_workflow(self) -> None:
        with patch.object(
            sys, "argv",
            ["ndpview-driver", "--info", "--controls", "--allow-partial-info", str(self.slide)],
        ), patch("ndpview_driver.run_info_controls", return_value=0) as combined:
            self.assertEqual(ndpview_driver.main(), 0)
        self.assertTrue(combined.call_args.kwargs["allow_partial"])

    def test_info_workflow_emits_json_then_closes_viewer(self) -> None:
        process = MagicMock()
        process.pid = 1234
        process.poll.return_value = None
        window = MagicMock()
        window.process_id.return_value = 1234
        desktop = MagicMock()
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(return_value=desktop)
        info = {field: "value" for field in ndpview_driver.INFO_FIELDS}
        info["Reference"] = "Subject 123"
        output = StringIO()

        with patch.dict(sys.modules, {"pywinauto": pywinauto}):
            with patch("ndpview_driver.os.name", "nt"):
                with patch(
                    "ndpview_driver.subprocess.Popen", return_value=process
                ) as popen:
                    with patch(
                        "ndpview_driver.wait_for_viewer_window",
                        return_value=window,
                    ):
                        with patch(
                            "ndpview_driver.extract_image_info",
                            return_value=info,
                        ):
                            with patch("ndpview_driver.time.sleep"):
                                with patch(
                                    "ndpview_driver.wait_for_process_exit",
                                    return_value=0,
                                ) as wait_for_exit:
                                    with redirect_stdout(output):
                                        result = ndpview_driver.run_info(
                                            ["viewer.exe", str(self.slide)],
                                            0.0,
                                        )

        self.assertEqual(result, 0)
        self.assertEqual(
            popen.call_args.args,
            (["viewer.exe", str(self.slide)],),
        )
        self.assert_c_locale_environment(popen.call_args)
        window.maximize.assert_called_once_with()
        self.assertEqual(
            window.set_focus.call_args_list,
            [call(), call()],
        )
        self.assertEqual(
            window.type_keys.call_args_list,
            [
                call("{F}", vk_packet=False),
                call("{F}", vk_packet=False),
            ],
        )
        wait_for_exit.assert_called_once_with(process, 0.0, 1234)
        self.assertEqual(
            output.getvalue(),
            json.dumps(
                ndpview_driver.normalize_info_values(info, str(self.slide)),
                ensure_ascii=False,
            )
            + "\n",
        )

    def test_controls_workflow_emits_json_and_closes_viewer(self) -> None:
        process = MagicMock()
        process.pid = 1234
        window = MagicMock()
        window.process_id.return_value = 1234
        viewer_desktop = MagicMock()
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(return_value=viewer_desktop)
        pywinauto.mouse = MagicMock()
        controls = {"Default gamma": 1.0, "Colour profile": None}
        output = StringIO()
        workflow_events = []
        controls_attempts = 0
        window.type_keys.side_effect = (
            lambda key, **_kwargs: workflow_events.append(("key", key))
        )
        window.set_focus.side_effect = lambda: workflow_events.append(
            ("focus",)
        )

        def click_reset(_mouse, _rectangle, position):
            workflow_events.append(("reset", position))

        def extract_controls(_window):
            nonlocal controls_attempts
            controls_attempts += 1
            workflow_events.append(("extract",))
            if controls_attempts == 1:
                raise ValueError("Image Controls panel did not open")
            return controls

        def finish_controls(_process, _delay, _process_id):
            workflow_events.append(("exit",))
            return 0

        with patch.dict(sys.modules, {"pywinauto": pywinauto}):
            with patch("ndpview_driver.os.name", "nt"):
                with patch(
                    "ndpview_driver.subprocess.Popen", return_value=process
                ) as popen:
                    with patch(
                        "ndpview_driver.wait_for_viewer_window",
                        return_value=window,
                    ):
                        with patch(
                            "ndpview_driver.extract_image_controls",
                            side_effect=extract_controls,
                        ):
                            with patch(
                                "ndpview_driver.image_controls_panel_visible",
                                return_value=False,
                            ):
                                with patch(
                                    "ndpview_driver.click_window_position",
                                    side_effect=click_reset,
                                ) as click:
                                    with patch("ndpview_driver.time.sleep"):
                                        with patch(
                                            "ndpview_driver.wait_for_process_exit",
                                            side_effect=finish_controls,
                                        ) as wait_for_exit:
                                            with redirect_stdout(output):
                                                result = (
                                                    ndpview_driver.run_controls(
                                                        [
                                                            "viewer.exe",
                                                            str(self.slide),
                                                        ],
                                                        0.0,
                                                    )
                                                )

        self.assertEqual(result, 0)
        self.assertEqual(
            popen.call_args.args,
            (["viewer.exe", str(self.slide)],),
        )
        self.assert_c_locale_environment(popen.call_args)
        window.maximize.assert_called_once_with()
        self.assertEqual(
            window.set_focus.call_args_list,
            [call(), call(), call(), call()],
        )
        self.assertEqual(
            window.type_keys.call_args_list,
            [
                call("{I}", vk_packet=False),
                call("{I}", vk_packet=False),
                call("{I}", vk_packet=False),
            ],
        )
        window.rectangle.assert_called_once_with()
        self.assertEqual(
            click.call_args_list,
            [
                call(
                    pywinauto.mouse,
                    window.rectangle.return_value,
                    ndpview_driver.CONTROLS_RESET_POSITION,
                ),
                call(
                    pywinauto.mouse,
                    window.rectangle.return_value,
                    ndpview_driver.CONTROLS_RESET_POSITION,
                ),
            ],
        )
        self.assertEqual(
            workflow_events,
            [
                ("focus",),
                ("focus",),
                ("key", "{I}"),
                ("reset", ndpview_driver.CONTROLS_RESET_POSITION),
                ("extract",),
                ("focus",),
                ("key", "{I}"),
                ("reset", ndpview_driver.CONTROLS_RESET_POSITION),
                ("extract",),
                ("focus",),
                ("key", "{I}"),
                ("exit",),
            ],
        )
        wait_for_exit.assert_called_once_with(process, 0.0, 1234)
        self.assertEqual(output.getvalue(), json.dumps(controls) + "\n")

    def test_info_controls_workflow_outputs_nested_json_in_sequence(self) -> None:
        process = MagicMock()
        process.poll.return_value = None
        window = MagicMock()
        desktop = MagicMock()
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(return_value=desktop)
        pywinauto.mouse = MagicMock()
        command = ["viewer.exe", str(self.slide)]
        info = {field: "value" for field in ndpview_driver.INFO_FIELDS}
        info["Reference"] = "Subject 123"
        controls = {"Default gamma": 1.0, "Colour profile": True}
        output = StringIO()
        workflow_events = []
        controls_attempts = 0
        window.type_keys.side_effect = (
            lambda key, **kwargs: workflow_events.append(
                ("key", key, kwargs)
            )
        )
        window.set_focus.side_effect = lambda: workflow_events.append(
            ("focus",)
        )
        click_calls = []

        def click_position(_mouse, _rectangle, position):
            click_calls.append(position)
            workflow_events.append(("click", position))

        def extract_controls(_window):
            nonlocal controls_attempts
            controls_attempts += 1
            workflow_events.append(("controls",))
            if controls_attempts == 1:
                raise ValueError("Image Controls panel did not open")
            return controls

        with ExitStack() as stack:
            stack.enter_context(patch.dict(sys.modules, {"pywinauto": pywinauto}))
            stack.enter_context(patch("ndpview_driver.os.name", "nt"))
            start_viewer = stack.enter_context(
                patch(
                    "ndpview_driver.start_viewer",
                    return_value=(process, window, 1234),
                )
            )
            stack.enter_context(
                patch(
                    "ndpview_driver.extract_image_info",
                    side_effect=lambda _window: (
                        workflow_events.append(("info",)) or info
                    ),
                )
            )
            stack.enter_context(
                patch(
                    "ndpview_driver.extract_image_controls",
                    side_effect=extract_controls,
                )
            )
            stack.enter_context(
                patch("ndpview_driver.image_controls_panel_visible", return_value=False)
            )
            stack.enter_context(
                patch(
                    "ndpview_driver.click_window_position",
                    side_effect=click_position,
                )
            )
            stack.enter_context(patch("ndpview_driver.time.sleep"))
            finish_viewer = stack.enter_context(
                patch("ndpview_driver.finish_viewer", return_value=0)
            )
            with redirect_stdout(output):
                result = ndpview_driver.run_info_controls(command, 0.0)

        self.assertEqual(result, 0)
        start_viewer.assert_called_once_with(command, desktop)
        finish_viewer.assert_called_once_with(process, 0.0, 1234)
        self.assertEqual(
            click_calls,
            [
                ndpview_driver.CONTROLS_RESET_POSITION,
                ndpview_driver.CONTROLS_RESET_POSITION,
            ],
        )
        self.assertEqual(
            window.type_keys.call_args_list,
            [
                call("{F}", vk_packet=False),
                call("{F}", vk_packet=False),
                call("{I}", vk_packet=False),
                call("{I}", vk_packet=False),
                call("{I}", vk_packet=False),
            ],
        )
        self.assertEqual(
            workflow_events,
            [
                ("key", "{F}", {"vk_packet": False}),
                ("info",),
                ("focus",),
                ("key", "{F}", {"vk_packet": False}),
                ("focus",),
                ("key", "{I}", {"vk_packet": False}),
                ("click", ndpview_driver.CONTROLS_RESET_POSITION),
                ("controls",),
                ("focus",),
                ("key", "{I}", {"vk_packet": False}),
                ("click", ndpview_driver.CONTROLS_RESET_POSITION),
                ("controls",),
                ("focus",),
                ("key", "{I}", {"vk_packet": False}),
            ],
        )
        self.assertEqual(
            output.getvalue(),
            json.dumps(
                {
                    "info": ndpview_driver.normalize_info_values(
                        info, str(self.slide)
                    ),
                    "controls": controls,
                },
                ensure_ascii=False,
            )
            + "\n",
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
        self.assert_c_locale_environment(popen.call_args)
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
            None,
            "jpeg",
        )

    def test_export_formats_route_and_validate_extensions(self) -> None:
        for export_format, extension in (
            ("JPEG", ".jpeg"),
            ("tiff", ".tif"),
            ("TIFF", ".tiff"),
            ("bmp", ".bmp"),
        ):
            with self.subTest(export_format=export_format, extension=extension):
                output_path = Path(self.temp_dir.name) / ("export" + extension)
                with patch("ndpview_driver.run_export", return_value=0) as export:
                    with patch.object(
                        sys, "argv",
                        ["ndpview-driver", "--format", export_format,
                         "--export", str(output_path), str(self.slide)],
                    ):
                        self.assertEqual(ndpview_driver.main(), 0)
                export.assert_called_once_with(
                    [ndpview_driver.DEFAULT_NDPVIEW, str(self.slide.resolve())],
                    output_path, None, None, export_format.lower(),
                )

        for extra_args in (
            ["--format", "tiff"],
            ["--format", "png", "--export", "export.png"],
            ["--format", "tiff", "--export", "export.jpg"],
            ["--export", "export.tiff"],
            ["--format", "bmp", "--export", "export.tiff"],
        ):
            with self.subTest(args=extra_args):
                with patch.object(
                    sys, "argv", ["ndpview-driver"] + extra_args + [str(self.slide)]
                ):
                    with self.assertRaises(SystemExit) as error:
                        ndpview_driver.main()
                self.assertEqual(error.exception.code, 2)

    def test_dmp_option_resolves_output_and_passes_slide(self) -> None:
        original_cwd = Path.cwd()
        os.chdir(self.temp_dir.name)
        try:
            with patch("ndpview_driver.run_dmp", return_value=0) as run_dmp:
                with patch.object(
                    sys,
                    "argv",
                    [
                        "ndpview-driver",
                        "--ndpview",
                        "viewer.exe",
                        "--dmp",
                        "small2.DMP",
                        "--colour_profile",
                        "true",
                        "--exit",
                        "slide.ndpi",
                    ],
                ):
                    self.assertEqual(ndpview_driver.main(), 0)
        finally:
            os.chdir(original_cwd)

        run_dmp.assert_called_once_with(
            ["viewer.exe", str(self.slide.resolve())],
            Path(self.temp_dir.name) / "small2.DMP",
            0.0,
            True,
        )

    def test_dmp_requires_slide_and_dmp_extension(self) -> None:
        with patch.object(
            sys, "argv", ["ndpview-driver", "--dmp", "dump.dmp"]
        ):
            with self.assertRaises(SystemExit) as missing_slide:
                ndpview_driver.main()
        self.assertEqual(missing_slide.exception.code, 2)

        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--dmp",
                "dump.txt",
                str(self.slide),
            ],
        ):
            with self.assertRaises(SystemExit) as invalid_extension:
                ndpview_driver.main()
        self.assertEqual(invalid_extension.exception.code, 2)

    def test_dmp_rejects_existing_output_path(self) -> None:
        dump_path = Path(self.temp_dir.name) / "existing.dmp"
        dump_path.touch()
        with patch.object(
            sys,
            "argv",
            [
                "ndpview-driver",
                "--dmp",
                str(dump_path),
                str(self.slide),
            ],
        ):
            with self.assertRaises(SystemExit) as error:
                ndpview_driver.main()
        self.assertEqual(error.exception.code, 2)

    def test_run_dmp_writes_dump_for_viewer_then_exits(self) -> None:
        process = MagicMock()
        process.pid = 1234
        window = MagicMock()
        window.process_id.return_value = 5678
        viewer_desktop = MagicMock()
        viewer_desktop.window.return_value = window
        pywinauto = types.ModuleType("pywinauto")
        pywinauto.Desktop = MagicMock(return_value=viewer_desktop)
        pywinauto.mouse = MagicMock()
        dump_path = Path(self.temp_dir.name) / "slide.dmp"
        events = []

        with patch.dict(sys.modules, {"pywinauto": pywinauto}), patch(
            "ndpview_driver.os.name", "nt"
        ), patch(
            "ndpview_driver.subprocess.Popen", return_value=process
        ) as popen, patch(
            "ndpview_driver.write_user_mode_minidump"
        ) as write_dump, patch(
            "ndpview_driver.prepare_colour_profile",
            side_effect=lambda *_args: events.append("colour_profile"),
        ) as prepare_colour_profile, patch(
            "ndpview_driver.wait_for_process_exit",
            side_effect=lambda *_args: events.append("exit") or 0,
        ) as wait_exit, patch("ndpview_driver.time.sleep"):
            write_dump.side_effect = lambda *_args: events.append("dump")
            self.assertEqual(
                ndpview_driver.run_dmp(
                    ["viewer.exe", str(self.slide)], dump_path, 0.0, True
                ),
                0,
            )

        self.assert_c_locale_environment(popen.call_args)
        window.maximize.assert_called_once_with()
        window.set_focus.assert_called_once_with()
        prepare_colour_profile.assert_called_once_with(
            window, pywinauto.mouse, window.rectangle.return_value, True
        )
        write_dump.assert_called_once_with(5678, dump_path)
        wait_exit.assert_called_once_with(process, 0.0, 5678)
        self.assertEqual(events, ["colour_profile", "dump", "exit"])

    def test_write_user_mode_minidump_uses_full_memory_flag(self) -> None:
        kernel32 = MagicMock()
        kernel32.OpenProcess.return_value = wintypes.HANDLE(1234)
        kernel32.CloseHandle.return_value = True
        dbghelp = MagicMock()
        dbghelp.MiniDumpWriteDump.return_value = True
        msvcrt = types.ModuleType("msvcrt")
        msvcrt.get_osfhandle = MagicMock(return_value=5678)
        dump_path = Path(self.temp_dir.name) / "normal.dmp"

        with patch.dict(sys.modules, {"msvcrt": msvcrt}), patch(
            "ctypes.WinDLL",
            side_effect=[kernel32, dbghelp],
        ), patch("ndpview_driver.os.name", "nt"):
            ndpview_driver.write_user_mode_minidump(4321, dump_path)

        kernel32.OpenProcess.assert_called_once_with(
            ndpview_driver.PROCESS_QUERY_INFORMATION
            | ndpview_driver.PROCESS_VM_READ,
            False,
            4321,
        )
        msvcrt.get_osfhandle.assert_called_once()
        dump_call = dbghelp.MiniDumpWriteDump.call_args
        self.assertEqual(dump_call.args[1], 4321)
        self.assertEqual(dump_call.args[2].value, 5678)
        self.assertEqual(dump_call.args[3], 0x00000002)
        self.assertEqual(dump_call.args[4:], (None, None, None))
        kernel32.CloseHandle.assert_called_once()
        self.assertEqual(
            kernel32.CloseHandle.call_args.args[0].value, 1234
        )
        self.assertTrue(dump_path.exists())

    def test_export_ok_position_uses_dialog_labels_not_fixed_coordinates(self) -> None:
        from PIL import Image

        image = Image.new("RGB", (1000, 1000))
        for button_y in (350, 460):
            with self.subTest(button_y=button_y):
                # OCR coordinates are relative to the doubled, cropped image.
                title_y = (200 - 80) * 2
                ok_y = (button_y - 80) * 2
                lines = [(title_y, 400, 600, ["Export", "Image"])]
                words = [
                    (ok_y, 685, 715, "OK"),
                    (ok_y, 845, 915, "ancel"),
                ]
                with patch(
                    "ndpview_driver.recognize_image",
                    return_value=(lines, words),
                ):
                    self.assertEqual(
                        ndpview_driver.find_export_ok_position(image),
                        (0.5, button_y / 1000),
                    )

    def test_export_ok_retries_and_never_clicks_unidentified_dialog(self) -> None:
        image = MagicMock()
        window = MagicMock()
        window.capture_as_image.return_value.convert.return_value = image
        mouse = MagicMock()
        rectangle = MagicMock()
        with patch(
            "ndpview_driver.find_export_ok_position",
            side_effect=[ValueError("not found"), (0.4, 0.3)],
        ), patch("ndpview_driver.click_window_position") as click, patch(
            "ndpview_driver.time.sleep"
        ):
            ndpview_driver.click_export_ok(window, mouse, rectangle)
        click.assert_called_once_with(mouse, rectangle, (0.4, 0.3))
        self.assertEqual(window.capture_as_image.call_count, 2)

        with patch(
            "ndpview_driver.find_export_ok_position",
            side_effect=ValueError("not found"),
        ), patch("ndpview_driver.click_window_position") as click, patch(
            "ndpview_driver.time.sleep"
        ):
            with self.assertRaisesRegex(TimeoutError, "not found"):
                ndpview_driver.click_export_ok(window, mouse, rectangle)
        click.assert_not_called()

    def test_export_ok_uses_tighter_ocr_crop_when_primary_finds_no_button(self) -> None:
        from PIL import Image

        image = Image.new("RGB", (1000, 1000))
        title = (80, 100, 300, ["Export", "Image"])
        ok = (380, 385, 415, "OK")
        cancel = (380, 545, 615, "Cancel")
        with patch(
            "ndpview_driver.recognize_image",
            side_effect=[([], []), ([title], [ok, cancel])],
        ):
            self.assertEqual(ndpview_driver.find_export_ok_position(image), (0.5, 0.35))

    def test_export_ok_rejects_missing_or_ambiguous_labels(self) -> None:
        from PIL import Image

        image = Image.new("RGB", (1000, 1000))
        title = (240, 400, 600, ["Export", "Image"])
        ok = (540, 685, 715, "OK")
        cancel = (540, 845, 915, "Cancel")
        for lines, words in (
            ([], [ok, cancel]),
            ([title], [ok]),
            ([title], [ok, (540, 745, 775, "OK"), cancel]),
        ):
            with self.subTest(lines=lines, words=words), patch(
                "ndpview_driver.recognize_image", return_value=(lines, words)
            ):
                with self.assertRaisesRegex(ValueError, "uniquely locate"):
                    ndpview_driver.find_export_ok_position(image)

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
            "FileTypeControlHost": MagicMock(),
        }
        format_control = controls["FileTypeControlHost"]
        format_control.selected_text.side_effect = [
            "JPEG Image (*.jpg,*.jpeg)",
            "Tagged Image File Format (*.tif,*.tiff)",
        ]
        control_types = {
            "1001": "Edit",
            "1": "Button",
            "2": "Button",
            "FileTypeControlHost": "ComboBox",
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
        output_path = Path(self.temp_dir.name) / "export.tiff"
        workflow_events = []
        pywinauto.mouse.click.side_effect = (
            lambda **_kwargs: workflow_events.append("click")
        )
        window.type_keys.side_effect = (
            lambda key, **_kwargs: workflow_events.append(key)
        )

        with patch.dict(
            sys.modules, {"pywinauto": pywinauto}
        ), patch(
            "ndpview_driver.wait_for_export_completion"
        ) as wait_export, patch(
            "ndpview_driver.find_export_ok_position", return_value=(0.45, 0.4)
        ), patch(
            "ndpview_driver.prepare_colour_profile",
            side_effect=lambda *_args: workflow_events.append(
                "colour_profile"
            ),
        ) as prepare_colour_profile:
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
                                    True,
                                    "tiff",
                                ),
                                0,
                            )

        self.assertEqual(
            popen.call_args.args,
            (["viewer.exe", str(self.slide)],),
        )
        self.assert_c_locale_environment(popen.call_args)
        wait_export.assert_not_called()
        window.maximize.assert_called_once_with()
        self.assertEqual(
            window.set_focus.call_args_list, [call(), call()]
        )
        viewer_desktop.window.assert_called_once_with(title="NDP.view 2")
        window.wait.assert_called_once_with(
            "exists visible enabled ready",
            timeout=ndpview_driver.SETTINGS_TIMEOUT,
        )
        window.rectangle.assert_called_once_with()
        prepare_colour_profile.assert_called_once_with(
            window, pywinauto.mouse, rectangle, True
        )
        self.assertEqual(
            workflow_events,
            ["colour_profile", "click", "^e", "click"],
        )
        window.type_keys.assert_called_once_with("^e", vk_packet=False)
        self.assertEqual(
            pywinauto.mouse.click.call_args_list,
            [
                call(coords=(317, 394)),
                call(coords=(701, 394)),
            ],
        )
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
        format_control.select.assert_called_once_with(1)
        self.assertEqual(
            file_name.set_focus.call_args_list, [call(), call()]
        )
        save_button.set_focus.assert_not_called()
        save_button.type_keys.assert_not_called()
        process.wait.assert_called_once_with()
        close_window.assert_not_called()

    def test_select_export_format_uses_and_checks_save_dialog_type(self) -> None:
        dialog = MagicMock()
        combo = MagicMock()
        combo.element_info.automation_id = "FileTypeControlHost"
        dialog.descendants.return_value = [combo]
        for name, index, label in (
            ("jpeg", 0, "JPEG Image (*.jpg,*.jpeg)"),
            ("tiff", 1, "Tagged Image File Format (*.tif,*.tiff)"),
            ("bmp", 2, "Windows Bitmap (*.bmp)"),
        ):
            with self.subTest(format=name):
                combo.reset_mock()
                combo.selected_text.side_effect = ["Other format (*.other)", label]
                ndpview_driver.select_export_format(dialog, name)
                combo.select.assert_called_once_with(index)

        combo.selected_text.side_effect = None
        combo.selected_text.return_value = "JPEG Image (*.jpg,*.jpeg)"
        with self.assertRaisesRegex(OSError, "could not select export format"):
            ndpview_driver.select_export_format(dialog, "tiff")
        dialog.descendants.return_value = []
        with self.assertRaisesRegex(OSError, "could not find the export format"):
            ndpview_driver.select_export_format(dialog, "bmp")

    def test_select_export_format_skips_already_selected_format(self) -> None:
        dialog = MagicMock()
        combo = MagicMock()
        combo.element_info.automation_id = "FileTypeControlHost"
        dialog.descendants.return_value = [combo]
        combo.select.side_effect = ValueError("selected item not in list")
        for name, label in (
            ("jpeg", "JPEG Image (*.jpg,*.jpeg)"),
            ("tiff", "Tagged Image File Format (*.tif,*.tiff)"),
            ("bmp", "Windows Bitmap (*.bmp)"),
        ):
            with self.subTest(format=name):
                combo.selected_text.return_value = label
                ndpview_driver.select_export_format(dialog, name)
        combo.select.assert_not_called()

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
            ["viewer.exe", str(self.slide.resolve())], output_path, 0.0, None, "jpeg"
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
            None,
            "jpeg",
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

        self.assertEqual(popen.call_args.args, (["viewer.exe"],))
        self.assert_c_locale_environment(popen.call_args)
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
