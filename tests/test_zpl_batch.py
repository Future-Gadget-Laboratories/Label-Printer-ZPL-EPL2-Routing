"""
Headless unit tests for zpl_batch and the config helpers in zpl_core.

No display and no printer are needed: win32print is replaced by an empty
stand-in module so zpl_core can be imported on Linux/macOS, and config
reads/writes are redirected to a temporary directory.

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""
import importlib
import json
import os
import sys
import tempfile
import tkinter as tk
import types
import unittest
from unittest import mock

# zpl_core imports win32print at module load; stub it so tests run anywhere.
sys.modules.setdefault("win32print", types.ModuleType("win32print"))

zpl_batch = importlib.import_module("zpl_batch")
zpl_core = importlib.import_module("zpl_core")


class ParseExtensionsTests(unittest.TestCase):
    def test_default_list_gets_dots_and_stays_in_order(self):
        self.assertEqual(
            zpl_batch.parse_extensions(".zpl .epl .epl2 .prn"),
            (".zpl", ".epl", ".epl2", ".prn"),
        )

    def test_bare_names_are_dotted_and_lower_cased(self):
        self.assertEqual(
            zpl_batch.parse_extensions("ZPL  EPL2\t.PRN"),
            (".zpl", ".epl2", ".prn"),
        )

    def test_blank_input_gives_empty_tuple(self):
        self.assertEqual(zpl_batch.parse_extensions("   "), ())


class CollectFilesTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name
        self._touch("b.EPL")
        self._touch("a.zpl")
        self._touch("notes.txt")
        os.mkdir(os.path.join(self.root, "sub"))
        self._touch(os.path.join("sub", "c.zpl"))
        os.mkdir(os.path.join(self.root, "folder.zpl"))  # dir, not a file

    def _touch(self, rel):
        with open(os.path.join(self.root, rel), "w", encoding="utf-8") as f:
            f.write("^XA^XZ")

    def test_flat_listing_is_sorted_and_case_insensitive(self):
        found = zpl_batch.collect_files(self.root, (".zpl", ".epl"), False)
        self.assertEqual(
            [os.path.basename(p) for p in found], ["a.zpl", "b.EPL"])

    def test_recursive_listing_includes_subfolders(self):
        found = zpl_batch.collect_files(self.root, (".zpl", ".epl"), True)
        self.assertEqual(
            [os.path.relpath(p, self.root) for p in found],
            sorted(["a.zpl", "b.EPL", os.path.join("sub", "c.zpl")]),
        )

    def test_no_extensions_matches_nothing(self):
        self.assertEqual(zpl_batch.collect_files(self.root, (), True), [])


class ValidateRequestTests(unittest.TestCase):
    def test_missing_folder_is_reported(self):
        msg = zpl_batch.validate_request("/definitely/not/here", "Printer")
        self.assertEqual(msg, "! Choose a valid folder first.")

    def test_empty_folder_is_reported(self):
        self.assertEqual(
            zpl_batch.validate_request("", "Printer"),
            "! Choose a valid folder first.")

    def test_missing_printer_is_reported(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(
                zpl_batch.validate_request(d, ""),
                "! Choose a printer first.")

    def test_valid_request_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(zpl_batch.validate_request(d, "Printer"))


class PrinterConfigTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.config = os.path.join(self._tmp.name, "config.json")
        patcher = mock.patch.object(zpl_core, "CONFIG_PATH", self.config)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_missing_config_loads_as_none(self):
        self.assertIsNone(zpl_core.load_printer())

    def test_save_then_load_round_trips_name(self):
        zpl_core.save_printer("OKI LD620D")
        self.assertEqual(zpl_core.load_printer(), "OKI LD620D")
        with open(self.config, "r", encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"printer": "OKI LD620D"})

    def test_malformed_config_loads_as_none(self):
        with open(self.config, "w", encoding="utf-8") as f:
            f.write("{not json")
        self.assertIsNone(zpl_core.load_printer())

    def test_empty_printer_value_loads_as_none(self):
        with open(self.config, "w", encoding="utf-8") as f:
            json.dump({"printer": ""}, f)
        self.assertIsNone(zpl_core.load_printer())


class HighDpiAwarenessTests(unittest.TestCase):
    """windll is faked, so these run on any platform."""

    def _fake_windll(self):
        fake = mock.MagicMock()
        patcher = mock.patch.object(zpl_batch.ctypes, "windll", fake,
                                    create=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        return fake

    def test_no_op_off_windows(self):
        fake = self._fake_windll()
        with mock.patch.object(zpl_batch.sys, "platform", "linux"):
            self.assertFalse(zpl_batch.enable_high_dpi_awareness())
        fake.shcore.SetProcessDpiAwareness.assert_not_called()

    def test_requests_per_monitor_awareness_on_windows(self):
        fake = self._fake_windll()
        with mock.patch.object(zpl_batch.sys, "platform", "win32"):
            self.assertTrue(zpl_batch.enable_high_dpi_awareness())
        fake.shcore.SetProcessDpiAwareness.assert_called_once_with(2)

    def test_api_missing_returns_false_instead_of_raising(self):
        fake = self._fake_windll()
        for exc in (AttributeError("no such export"), OSError("no shcore")):
            with self.subTest(exc=type(exc).__name__):
                fake.shcore.SetProcessDpiAwareness.side_effect = exc
                with mock.patch.object(zpl_batch.sys, "platform", "win32"):
                    self.assertFalse(zpl_batch.enable_high_dpi_awareness())


class BatchWindowTests(unittest.TestCase):
    """Builds the real window; skipped automatically when no display exists."""

    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as exc:
            self.skipTest(f"no display available: {exc}")
        self.addCleanup(self.root.destroy)
        for patcher in (
            mock.patch.object(zpl_core, "list_printers",
                              return_value=["Printer A", "Printer B"]),
            mock.patch.object(zpl_core, "resolve_printer",
                              return_value="Printer B"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_printer_list_and_saved_choice_are_loaded(self):
        app = zpl_batch.BatchApp(self.root)
        self.assertEqual(app.printer_var.get(), "Printer B")
        self.assertEqual(list(app.printer_cb["values"]),
                         ["Printer A", "Printer B"])

    def test_minsize_matches_grid_request(self):
        zpl_batch.BatchApp(self.root)
        self.root.update_idletasks()
        self.assertEqual(
            self.root.minsize(),
            (self.root.winfo_reqwidth(), self.root.winfo_reqheight()))

    def test_log_expands_in_both_directions(self):
        app = zpl_batch.BatchApp(self.root)
        self.assertEqual(set(app.log.grid_info()["sticky"]), set("nsew"))

    def test_start_without_folder_logs_reason_and_does_not_print(self):
        app = zpl_batch.BatchApp(self.root)
        app.folder_var.set("")
        with mock.patch.object(zpl_batch.threading, "Thread") as thread:
            app.start()
        thread.assert_not_called()
        self.assertIn("Choose a valid folder first.",
                      app.log.get("1.0", "end"))


if __name__ == "__main__":
    unittest.main()
