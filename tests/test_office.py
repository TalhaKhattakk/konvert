"""These drive the real Office apps, so they are slow. Skip with -m "not office"."""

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
    assert office._running("winword.exe") <= before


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
