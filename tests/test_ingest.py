import io

import pymupdf
import pytest
from PIL import Image

from claimshield import ingest as ingest_module
from claimshield import llm, ocr
from claimshield.ingest import IngestError, ingest
from claimshield.ocr import OcrResult

LONG_LINE = "Discharge summary for acute appendicitis with laparoscopic surgery"


def image_bytes(fmt="PNG", size=(60, 40)):
    buffer = io.BytesIO()
    Image.new("RGB", size, "white").save(buffer, fmt)
    return buffer.getvalue()


def pdf_bytes(*pages, **save_options):
    """Each page is a text string, or None for a scanned (image only) page."""
    pdf = pymupdf.open()
    for content in pages:
        page = pdf.new_page()
        if content is None:
            page.insert_image(page.rect, stream=image_bytes())
        else:
            page.insert_text((72, 72), content)
    return pdf.tobytes(**save_options)


@pytest.fixture
def fake_ocr(monkeypatch):
    calls = []

    def run(jpeg, claim_id=None):
        calls.append(jpeg)
        return OcrResult("scanned text", "gemini_vision")

    monkeypatch.setattr(ingest_module, "ocr_image", run)
    return calls


def test_text_file_keeps_urdu_and_numbers_lines():
    doc = ingest("note.TXT", "Line one\r\nمریض\r\n".encode("utf-8-sig"))
    assert doc.lines == [(1, "Line one"), (2, "مریض")]
    assert doc.ocr_method == "none"


def test_windows_encoded_text_is_readable():
    assert ingest("a.txt", "38°C".encode("cp1252")).text == "38°C"


def test_pdf_with_text_layer_skips_ocr(fake_ocr):
    doc = ingest("a.pdf", pdf_bytes(LONG_LINE))
    assert LONG_LINE in doc.text
    assert (doc.ocr_method, fake_ocr) == ("none", [])


def test_only_scanned_pdf_pages_use_ocr(fake_ocr):
    doc = ingest("a.pdf", pdf_bytes(LONG_LINE, None))
    assert LONG_LINE in doc.text and "scanned text" in doc.text
    assert (doc.ocr_method, len(fake_ocr)) == ("gemini_vision", 1)


def test_scanned_page_limit_warns_once(fake_ocr, monkeypatch):
    monkeypatch.setattr(ingest_module, "MAX_OCR_PAGES", 1)
    doc = ingest("a.pdf", pdf_bytes(None, None, None))
    assert len(fake_ocr) == 1
    assert len(doc.warnings) == 1 and "Page 2 onward" in doc.warnings[0]


def test_image_is_converted_and_resized_for_ocr(fake_ocr):
    doc = ingest("photo.png", image_bytes(size=(4000, 1000)))
    assert doc.text == "scanned text"
    with Image.open(io.BytesIO(fake_ocr[0])) as sent:
        assert sent.format == "JPEG" and max(sent.size) == ingest_module.MAX_IMAGE_SIDE


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("a.exe", b"x"),
        ("a.txt", b""),
        ("a.pdf", b"not a pdf"),
        ("a.png", b"not an image"),
        ("a.pdf", pdf_bytes(LONG_LINE, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="x")),
    ],
    ids=["type", "empty", "bad-pdf", "bad-image", "locked-pdf"],
)
def test_unusable_files_raise_clear_error(name, data):
    with pytest.raises(IngestError, match=name):
        ingest(name, data)


def fail_llm(*args, **kwargs):
    raise llm.LLMError("AI down.")


def test_tesseract_is_used_when_llm_fails(monkeypatch):
    monkeypatch.setattr(llm, "generate_json", fail_llm)
    monkeypatch.setattr(ocr.pytesseract, "image_to_string", lambda *a, **k: "backup text\n")
    doc = ingest("a.png", image_bytes())
    assert (doc.text, doc.ocr_method) == ("backup text", "tesseract")
    assert "check it carefully" in doc.warnings[0]


def test_missing_tesseract_does_not_crash(monkeypatch):
    def missing(*args, **kwargs):
        raise ocr.pytesseract.TesseractNotFoundError()

    monkeypatch.setattr(llm, "generate_json", fail_llm)
    monkeypatch.setattr(ocr.pytesseract, "image_to_string", missing)
    doc = ingest("a.png", image_bytes())
    assert (doc.text, doc.ocr_method) == ("", "failed")
    assert doc.warnings
