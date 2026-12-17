import sys
from unittest import mock

import pytest

import zpl_core
import zpl_print

DATA = b"^XA^FO50,50^FDHello^FS^XZ"
OTHER_DATA = b"^XA^FO10,10^FDWorld^FS^XZ"


@pytest.fixture
def worker(spooler, monkeypatch):
    """Run zpl_print.main() with argv set, a fixed printer and a mock error box.

    Returns a callable that yields the exit status: 0 when main() returns
    normally, otherwise the code passed to sys.exit().
    """
    error_box = mock.Mock(name="error_box")
    monkeypatch.setattr(zpl_core, "error_box", error_box)
    monkeypatch.setattr(zpl_core, "load_printer", lambda: "Zebra")

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["zpl_print.py", *args])
        try:
            zpl_print.main()
        except SystemExit as e:
            return e.code
        return 0

    run.error_box = error_box
    run.spooler = spooler
    return run


def test_single_file_sends_one_raw_job_and_exits_cleanly(worker, tmp_path):
    label = tmp_path / "label.zpl"
    label.write_bytes(DATA)

    assert worker(str(label)) == 0

    worker.spooler.OpenPrinter.assert_called_once_with("Zebra")
    worker.spooler.StartDocPrinter.assert_called_once_with(
        "HANDLE", 1, ("label.zpl", None, "RAW")
    )
    worker.spooler.WritePrinter.assert_called_once_with("HANDLE", DATA)
    worker.error_box.assert_not_called()


def test_every_file_argument_sends_its_own_raw_job_in_order(worker, tmp_path):
    first = tmp_path / "a.zpl"
    second = tmp_path / "b.epl2"
    first.write_bytes(DATA)
    second.write_bytes(OTHER_DATA)

    assert worker(str(first), str(second)) == 0

    assert worker.spooler.StartDocPrinter.call_args_list == [
        mock.call("HANDLE", 1, ("a.zpl", None, "RAW")),
        mock.call("HANDLE", 1, ("b.epl2", None, "RAW")),
    ]
    assert worker.spooler.WritePrinter.call_args_list == [
        mock.call("HANDLE", DATA),
        mock.call("HANDLE", OTHER_DATA),
    ]
    assert worker.spooler.OpenPrinter.call_count == 2
    worker.error_box.assert_not_called()


def test_failure_on_one_file_stops_the_batch_and_reports_it(worker, tmp_path):
    first = tmp_path / "a.zpl"
    second = tmp_path / "b.zpl"
    third = tmp_path / "c.zpl"
    first.write_bytes(DATA)
    second.write_bytes(OTHER_DATA)
    third.write_bytes(DATA)

    def write(handle, data):
        if data == OTHER_DATA:
            raise RuntimeError("spooler went away")
        return len(data)

    worker.spooler.WritePrinter.side_effect = write

    assert worker(str(first), str(second), str(third)) == 1

    assert worker.spooler.StartDocPrinter.call_count == 2
    message = worker.error_box.call_args[0][0]
    assert "b.zpl" in message
    assert "c.zpl" not in message
    worker.error_box.assert_called_once()


def test_missing_file_among_several_prints_nothing(worker, tmp_path):
    present = tmp_path / "a.zpl"
    present.write_bytes(DATA)
    missing = tmp_path / "gone.zpl"

    assert worker(str(present), str(missing)) == 1

    assert "gone.zpl" in worker.error_box.call_args[0][0]
    assert worker.spooler.method_calls == []


def test_no_arguments_reports_and_prints_nothing(worker):
    assert worker() == 1

    worker.error_box.assert_called_once()
    assert "No file specified." in worker.error_box.call_args[0][0]
    assert worker.spooler.method_calls == []


def test_missing_file_reports_and_prints_nothing(worker, tmp_path):
    missing = tmp_path / "gone.zpl"

    assert worker(str(missing)) == 1

    assert "File not found" in worker.error_box.call_args[0][0]
    assert worker.spooler.method_calls == []


def test_no_printer_reports_and_prints_nothing(worker, tmp_path, monkeypatch):
    label = tmp_path / "label.zpl"
    label.write_bytes(DATA)
    monkeypatch.setattr(zpl_core, "load_printer", lambda: None)
    monkeypatch.setattr(zpl_core, "default_printer", lambda: None)

    assert worker(str(label)) == 1

    assert "No printer configured" in worker.error_box.call_args[0][0]
    assert worker.spooler.method_calls == []


def test_spooler_failure_reports_file_and_printer_then_exits_1(worker, tmp_path):
    label = tmp_path / "label.zpl"
    label.write_bytes(DATA)
    worker.spooler.WritePrinter.side_effect = RuntimeError("spooler went away")

    assert worker(str(label)) == 1

    message = worker.error_box.call_args[0][0]
    assert "Print job failed." in message
    assert "label.zpl" in message
    assert "Zebra" in message
    assert "spooler went away" in message
