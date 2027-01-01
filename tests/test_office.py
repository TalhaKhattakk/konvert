"""These drive the real Office apps, so they are slow. Skip with -m "not office"."""

import threading
import time

import docx
import pypdfium2 as pdfium
import pytest

from konvert import engine
from konvert.converters import office
from konvert.engine import ConversionError

pytestmark = pytest.mark.office


def needs(app):
    return pytest.mark.skipif(not office.has_office(app), reason=f"needs Microsoft {app}")


@pytest.fixture(autouse=True)
def short_timeout(monkeypatch):
    monkeypatch.setattr(office, "OFFICE_TIMEOUT", 60)


def only_these_left(program, before):
    """Office takes a moment to disappear after it's told to quit."""
    deadline = time.monotonic() + 10
    while not office._running(program) <= before:
        if time.monotonic() > deadline:
            return False
        time.sleep(0.1)
    return True


def pdf_text(path):
    with pdfium.PdfDocument(path) as document:
        return "\n".join(page.get_textpage().get_text_bounded() for page in document)


@pytest.fixture
def report(tmp_path):
    path = tmp_path / "Q3 report (final).docx"
    document = docx.Document()
    document.add_heading("Quarterly report")
    document.add_paragraph("Konvert works with Word.")
    document.save(str(path))
    return path


@needs("Word")
def test_word_to_pdf(report):
    pdf = engine.convert(report, "pdf")
    assert pdf.name == "Q3 report (final).pdf"
    assert "Konvert works with Word." in pdf_text(pdf)


@pytest.mark.skipif(not office.word_opens_pdfs(), reason="Word would stop to show its PDF message")
def test_pdf_to_word(report):
    back = engine.convert(engine.convert(report, "pdf"), "docx")
    assert back.name == "Q3 report (final) (1).docx"
    assert "Konvert works with Word." in "\n".join(p.text for p in docx.Document(str(back)).paragraphs)


@needs("Word")
def test_stuck_word_is_stopped(report, monkeypatch):
    monkeypatch.setattr(office, "OFFICE_TIMEOUT", 3)
    before = office._running("winword.exe")

    def never_finishes(word):
        while True:
            word.Version
            time.sleep(0.2)

    with pytest.raises(ConversionError, match="took too long"):
        office._use_office("Word", report, never_finishes)
    assert only_these_left("winword.exe", before)


@needs("Word")
def test_a_batch_reuses_word_and_survives_a_bad_file(report, monkeypatch):
    started = []
    real = office._OfficeApp.__init__
    monkeypatch.setattr(office._OfficeApp, "__init__", lambda self, name: (started.append(name), real(self, name))[1])
    before = office._running("winword.exe")
    broken = report.with_name("broken.docx")
    broken.write_bytes(b"PK\x03\x04 nonsense")
    with office.keep_open():
        for _ in range(3):
            engine.convert(report, "pdf")
        assert started == ["Word"]
        with pytest.raises(ConversionError):
            engine.convert(broken, "pdf")
        assert "Konvert works" in pdf_text(engine.convert(report, "pdf"))
    assert started == ["Word", "Word"]
    assert only_these_left("winword.exe", before)


@needs("Word")
def test_cancelling_stops_word_quickly(report):
    before = office._running("winword.exe")
    event = threading.Event()
    token = engine.cancelling.set(event)
    threading.Timer(1, event.set).start()

    def never_finishes(word):
        while True:
            word.Version
            time.sleep(0.2)

    began = time.monotonic()
    try:
        with pytest.raises(engine.Cancelled):
            office._use_office("Word", report, never_finishes)
    finally:
        engine.cancelling.reset(token)
    assert time.monotonic() - began < 15
    assert only_these_left("winword.exe", before)


@pytest.mark.skipif(not office.word_can_open_pdfs(), reason="needs Word 2013 or later")
def test_cancelling_a_pdf_stops_words_helper_too(report, monkeypatch):
    monkeypatch.setattr(office, "word_opens_pdfs", lambda: True)
    words = office._running("winword.exe")
    pdf = engine.convert(report, "pdf")
    assert only_these_left("winword.exe", words)
    helpers = office._running("pdfreflow.exe")
    event = threading.Event()

    def cancel_once_it_starts():
        deadline = time.monotonic() + 30
        while office._running("pdfreflow.exe") <= helpers and time.monotonic() < deadline:
            time.sleep(0.05)
        event.set()

    token = engine.cancelling.set(event)
    threading.Thread(target=cancel_once_it_starts, daemon=True).start()
    try:
        with pytest.raises(engine.Cancelled):
            engine.convert(pdf, "docx")
    finally:
        engine.cancelling.reset(token)
    assert only_these_left("winword.exe", words)
    assert only_these_left("pdfreflow.exe", helpers)


@needs("Word")
def test_cancelling_never_closes_what_someone_is_working_on(report, monkeypatch):
    app = office._OfficeApp("Word")
    stopped = []
    monkeypatch.setattr(office, "_stop", lambda pid: stopped.append(pid))
    try:
        app._stop()
        assert stopped == [app._process], "a hidden Word is ours to stop"
        app._app.Visible = True
        app._stop()
        assert len(stopped) == 1, "a visible one isn't"
    finally:
        app.close()


@needs("Word")
def test_word_to_image_goes_through_pdf(report):
    assert engine.convert(report, "png").suffix == ".png"


@needs("Word")
def test_damaged_word_file_fails_cleanly(tmp_path):
    path = tmp_path / "broken.docx"
    path.write_bytes(b"PK\x03\x04 nonsense")
    with pytest.raises(ConversionError):
        engine.convert(path, "pdf")


@needs("Excel")
def test_excel_to_pdf(tmp_path):
    path = tmp_path / "budget.xlsx"

    def make(excel):
        book = excel.Workbooks.Add()
        book.Worksheets(1).Range("A1").Value = "Budget total"
        book.SaveAs(str(path), 51)
        book.Close(False)

    office._use_office("Excel", path, make)
    assert "Budget total" in pdf_text(engine.convert(path, "pdf"))


@needs("PowerPoint")
def test_powerpoint_to_pdf(tmp_path):
    path = tmp_path / "deck.pptx"

    def make(powerpoint):
        deck = powerpoint.Presentations.Add(WithWindow=False)
        deck.Slides.Add(1, 1).Shapes(1).TextFrame.TextRange.Text = "Hello slides"
        deck.SaveAs(str(path))
        deck.Close()

    office._use_office("PowerPoint", path, make)
    assert "Hello slides" in pdf_text(engine.convert(path, "pdf"))
