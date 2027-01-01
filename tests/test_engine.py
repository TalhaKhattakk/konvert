import subprocess
import sys
import threading
from pathlib import Path

import docx
import pypdfium2 as pdfium
import pytest
from PIL import Image

from konvert import cli, engine
from konvert.engine import ConversionError


@pytest.fixture
def photo(tmp_path):
    path = tmp_path / "photo.jpg"
    Image.effect_noise((400, 300), 60).convert("RGB").save(path, quality=90)
    return path


@pytest.fixture
def logo(tmp_path):
    path = tmp_path / "logo.png"
    image = Image.new("RGBA", (300, 200), (0, 0, 0, 0))
    image.paste((255, 0, 0, 255), (100, 50, 200, 150))
    image.save(path)
    return path


def page_count(path):
    with pdfium.PdfDocument(path) as document:
        return len(document)


@pytest.mark.parametrize("source", ["jpg", "png", "webp", "bmp", "gif", "tiff", "ico", "heic"])
@pytest.mark.parametrize("target", ["jpg", "png", "webp", "bmp", "gif", "tiff", "ico", "pdf"])
def test_every_image_pair(tmp_path, source, target):
    if source == target:
        pytest.skip("same format")
    path = tmp_path / f"in.{source}"
    if source == "heic":  # Konvert can't write these, so there is one ready-made.
        path.write_bytes((Path(__file__).parent / "red.heic").read_bytes())
    else:
        Image.new("RGB", (64, 64), (200, 30, 30)).save(path, {"jpg": "JPEG"}.get(source, source.upper()))
    result = engine.convert(path, target)
    assert result == tmp_path / f"in.{target}"
    if target == "pdf":
        with pdfium.PdfDocument(result) as document:
            image = document[0].render().to_pil().convert("RGB")
    else:
        with Image.open(result) as opened:
            assert opened.format == {"jpg": "JPEG"}.get(target, target.upper())
            image = opened.convert("RGB")
    red, green, blue = image.getpixel((image.width // 2, image.height // 2))
    assert red > 180 and green < 60 and blue < 60


def test_transparency_becomes_white_in_jpg_and_pdf(logo):
    with Image.open(engine.convert(logo, "jpg")) as image:
        assert min(image.getpixel((5, 5))) > 245
        assert image.getpixel((150, 100))[0] > 240
    with pdfium.PdfDocument(engine.convert(logo, "pdf")) as document:
        assert min(document[0].render().to_pil().convert("RGB").getpixel((5, 5))) > 245


def test_transparency_survives_in_webp(logo):
    with Image.open(engine.convert(logo, "webp")) as image:
        assert image.convert("RGBA").getpixel((5, 5))[3] == 0


def test_icon_is_square(logo):
    with Image.open(engine.convert(logo, "ico")) as image:
        assert image.size == (256, 256)


@pytest.mark.parametrize("target", ["png", "webp", "pdf"])
def test_sideways_phone_photo_is_turned_upright(tmp_path, target):
    path = tmp_path / "phone.jpg"
    exif = Image.Exif()
    exif[0x0112] = 6  # The camera was held upright: stored 200x100, shown 100x200.
    Image.new("RGB", (200, 100), "blue").save(path, exif=exif)
    result = engine.convert(path, target)
    if target == "pdf":
        with pdfium.PdfDocument(result) as document:
            width, height = document[0].get_size()
    else:
        with Image.open(result) as image:
            width, height = image.size
            assert image.getexif().get(0x0112, 1) == 1
    assert height == pytest.approx(width * 2, rel=0.02)


def test_sixteen_bit_grey_is_scaled_not_clipped(tmp_path):
    path = tmp_path / "scan.png"
    Image.new("I;16", (20, 20), 32768).save(path)
    with Image.open(engine.convert(path, "jpg")) as image:
        assert 120 < image.convert("L").getpixel((10, 10)) < 136


def test_cmyk_jpg(tmp_path):
    path = tmp_path / "print.jpg"
    Image.new("CMYK", (40, 40), (0, 255, 255, 0)).save(path)
    for target in ("png", "pdf"):
        assert engine.convert(path, target).exists()


def test_animated_gif_stays_animated(tmp_path):
    path = tmp_path / "wave.gif"
    frames = [Image.new("RGB", (30, 30), c) for c in ("red", "green", "blue")]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=80, loop=0)
    with Image.open(engine.convert(path, "webp")) as image:
        assert image.n_frames == 3


def test_jpg_goes_into_pdf_without_recompression(photo):
    assert photo.read_bytes()[-2000:] in engine.convert(photo, "pdf").read_bytes()


def test_huge_photo_gets_a_normal_page(tmp_path):
    path = tmp_path / "big.png"
    Image.new("L", (4000, 3000)).save(path)
    with pdfium.PdfDocument(engine.convert(path, "pdf")) as document:
        assert max(document[0].get_size()) == pytest.approx(842, abs=1)


def test_combine_images(photo, logo):
    result = engine.combine([photo, logo])
    assert result.name == "photo + 1 more.pdf"
    assert page_count(result) == 2


def test_multi_page_tiff_to_pdf(tmp_path):
    path = tmp_path / "fax.tiff"
    pages = [Image.new("L", (50, 50), shade) for shade in (0, 100, 200)]
    pages[0].save(path, save_all=True, append_images=pages[1:])
    assert page_count(engine.convert(path, "pdf")) == 3


def test_pdf_pages_become_images(photo, logo):
    single = engine.convert(photo, "pdf")
    assert engine.convert(single, "png").name == "photo.png"
    folder = engine.convert(engine.combine([photo, logo]), "jpg")
    assert folder.name == "photo + 1 more (JPG)"
    assert [p.name for p in sorted(folder.iterdir())] == ["photo + 1 more - 01.jpg", "photo + 1 more - 02.jpg"]


def test_scanned_pdf_has_no_text(photo):
    with pytest.raises(ConversionError, match="probably a scan"):
        engine.convert(engine.convert(photo, "pdf"), "txt")


def test_docx_to_text(tmp_path):
    path = tmp_path / "notes.docx"
    document = docx.Document()
    document.add_paragraph("Héllo Konvert")
    table = document.add_table(1, 2)
    table.cell(0, 0).text, table.cell(0, 1).text = "a", "b"
    document.add_paragraph("After")
    document.save(str(path))
    assert engine.convert(path, "txt").read_text("utf-8") == "Héllo Konvert\na\tb\nAfter\n"


def test_never_overwrites(photo):
    first, second, third = (engine.convert(photo, "png") for _ in range(3))
    assert [p.name for p in (first, second, third)] == ["photo.png", "photo (1).png", "photo (2).png"]


def test_failure_leaves_nothing_behind(tmp_path):
    for name in ("fake.jpg", "fake.pdf", "fake.docx"):
        (tmp_path / name).write_bytes(b"not really")
    for name, target in (("fake.jpg", "png"), ("fake.pdf", "png"), ("fake.docx", "txt")):
        with pytest.raises(ConversionError):
            engine.convert(tmp_path / name, target)
    assert len(list(tmp_path.iterdir())) == 3


def test_cancelling_leaves_nothing_behind(photo, logo):
    pdf = engine.combine([photo, logo])
    before = set(photo.parent.iterdir())
    event = threading.Event()
    event.set()
    token = engine.cancelling.set(event)
    try:
        for job in (lambda: engine.convert(photo, "png"), lambda: engine.convert(pdf, "jpg"),
                    lambda: engine.combine([photo, logo])):
            with pytest.raises(engine.Cancelled):
                job()
    finally:
        engine.cancelling.reset(token)
    assert set(photo.parent.iterdir()) == before


def test_helpful_refusals(tmp_path, photo):
    with pytest.raises(ConversionError, match="Can't find"):
        engine.convert(tmp_path / "gone.jpg", "png")
    with pytest.raises(ConversionError, match="already JPG"):
        engine.convert(photo, "jpeg")
    with pytest.raises(ConversionError, match="can't turn JPG into TXT"):
        engine.convert(photo, "txt")


def test_targets_are_shared_by_all_files():
    assert engine.targets_for([]) == []
    assert engine.targets_for("a.zip") == []
    assert engine.targets_for("a.JPEG")[0] == "pdf"
    mixed = engine.targets_for(["a.heic", "b.pdf"])
    assert "jpg" in mixed and "pdf" in mixed and "txt" not in mixed
    assert "jpg" not in engine.targets_for(["a.jpg", "b.jpeg"])
    assert {"jpg", "png"} <= set(engine.targets_for(["a.jpg", "b.png"]))


def test_unreachable_folder_is_explained(photo):
    with pytest.raises(ConversionError, match="Can't save to"):
        engine.convert(photo, "png", photo / "inside a file")


def test_first_use_from_two_threads_at_once():
    code = (
        "import threading; from konvert import engine; "
        "threading.Thread(target=engine.supported_sources).start(); "
        "assert 'pdf' in engine.targets_for('a.png')"
    )
    subprocess.run([sys.executable, "-c", code], check=True)


def test_command_line(photo, tmp_path, capsys):
    out = tmp_path / "out"
    assert cli.main([str(photo), "--to", "webp", "--out", str(out)]) == 0
    assert (out / "photo.webp").exists()
    assert cli.main([str(tmp_path / "gone.png"), "--to", "jpg"]) == 1
    assert "Can't find" in capsys.readouterr().err
