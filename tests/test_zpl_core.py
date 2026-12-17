from unittest import mock

import pytest

import zpl_core

DATA = b"^XA^FO50,50^FDHello^FS^XZ"
END_TAIL = ["EndPagePrinter", "EndDocPrinter", "ClosePrinter"]


@pytest.fixture
def spooler(monkeypatch):
    fake = mock.MagicMock(name="win32print")
    fake.OpenPrinter.return_value = "HANDLE"
    fake.WritePrinter.side_effect = lambda handle, data: len(data)
    monkeypatch.setattr(zpl_core, "win32print", fake)
    return fake


def call_names(fake):
    return [c[0] for c in fake.method_calls]


def test_successful_job_ends_page_and_doc_then_closes(spooler):
    zpl_core.send_raw("Zebra", DATA, "label.zpl")

    assert call_names(spooler) == [
        "OpenPrinter",
        "StartDocPrinter",
        "StartPagePrinter",
        "WritePrinter",
        *END_TAIL,
    ]
    spooler.OpenPrinter.assert_called_once_with("Zebra")
    spooler.StartDocPrinter.assert_called_once_with(
        "HANDLE", 1, ("label.zpl", None, "RAW")
    )
    spooler.WritePrinter.assert_called_once_with("HANDLE", DATA)
    spooler.ClosePrinter.assert_called_once_with("HANDLE")


def test_write_failure_still_ends_page_and_doc(spooler):
    spooler.WritePrinter.side_effect = RuntimeError("spooler went away")

    with pytest.raises(RuntimeError, match="spooler went away"):
        zpl_core.send_raw("Zebra", DATA)

    assert call_names(spooler)[-3:] == END_TAIL


def test_short_write_raises_and_still_ends_job(spooler):
    spooler.WritePrinter.side_effect = lambda handle, data: len(data) - 10

    with pytest.raises(OSError, match="short write"):
        zpl_core.send_raw("Zebra", DATA)

    assert call_names(spooler)[-3:] == END_TAIL


def test_exact_write_count_does_not_raise(spooler):
    zpl_core.send_raw("Zebra", DATA)

    spooler.ClosePrinter.assert_called_once_with("HANDLE")


def test_start_page_failure_ends_doc_without_end_page(spooler):
    spooler.StartPagePrinter.side_effect = RuntimeError("no page")

    with pytest.raises(RuntimeError, match="no page"):
        zpl_core.send_raw("Zebra", DATA)

    assert call_names(spooler) == [
        "OpenPrinter",
        "StartDocPrinter",
        "StartPagePrinter",
        "EndDocPrinter",
        "ClosePrinter",
    ]


def test_start_doc_failure_only_closes_handle(spooler):
    spooler.StartDocPrinter.side_effect = RuntimeError("no doc")

    with pytest.raises(RuntimeError, match="no doc"):
        zpl_core.send_raw("Zebra", DATA)

    assert call_names(spooler) == ["OpenPrinter", "StartDocPrinter", "ClosePrinter"]


def test_write_failure_survives_cleanup_failure(spooler):
    original = RuntimeError("write failed")
    spooler.WritePrinter.side_effect = original
    spooler.EndPagePrinter.side_effect = RuntimeError("end page failed")

    with pytest.raises(RuntimeError) as exc:
        zpl_core.send_raw("Zebra", DATA)

    assert exc.value is original
    assert call_names(spooler)[-3:] == END_TAIL


def test_end_doc_failure_still_closes_handle(spooler):
    error = RuntimeError("end doc failed")
    spooler.EndDocPrinter.side_effect = error

    with pytest.raises(RuntimeError) as exc:
        zpl_core.send_raw("Zebra", DATA)

    assert exc.value is error
    assert call_names(spooler)[-3:] == END_TAIL


def test_short_write_survives_cleanup_failure(spooler):
    spooler.WritePrinter.side_effect = lambda handle, data: len(data) - 1
    spooler.EndPagePrinter.side_effect = RuntimeError("end page failed")

    with pytest.raises(OSError, match="short write"):
        zpl_core.send_raw("Zebra", DATA)

    assert call_names(spooler)[-3:] == END_TAIL
