"""Turn an uploaded PDF, image or text file into a Document with numbered lines."""

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import PurePath

import pymupdf
from PIL import Image, ImageOps

from claimshield.ocr import ocr_image

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
SUPPORTED_TYPES = {".pdf", ".txt"} | IMAGE_TYPES
MIN_PAGE_CHARS = 50  # a PDF page with less text than this is treated as scanned
MAX_OCR_PAGES = 15
MAX_IMAGE_SIDE = 2200
OCR_DPI = 200


class IngestError(ValueError):
    """The file cannot be read. The message is safe to show in the UI."""


@dataclass
class Document:
    filename: str
    text: str
    sha256: str
    ocr_method: str  # "none" | "gemini_vision" | "tesseract" | "failed" | "mixed"
    warnings: list[str] = field(default_factory=list)

    @property
    def lines(self) -> list[tuple[int, str]]:
        """Lines numbered from 1, used for citations."""
        return list(enumerate(self.text.split("\n"), start=1))


def ingest(filename: str, data: bytes, claim_id: int | None = None) -> Document:
    """Read one uploaded file. Raises IngestError when the file itself is unusable."""
    suffix = PurePath(filename).suffix.lower()
    if suffix not in SUPPORTED_TYPES:
        raise IngestError(f"{filename}: unsupported file type. Use PDF, an image or .txt.")
    if not data:
        raise IngestError(f"{filename}: the file is empty.")

    warnings: list[str] = []
    if suffix == ".pdf":
        text, methods = _read_pdf(filename, data, claim_id, warnings)
    elif suffix == ".txt":
        text, methods = _decode_text(data), set()
    else:
        text, methods = _read_image(filename, data, claim_id, warnings)

    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        warnings.append("No text was found in this file.")
    method = "none" if not methods else methods.pop() if len(methods) == 1 else "mixed"
    return Document(filename, text, hashlib.sha256(data).hexdigest(), method, warnings)


def _decode_text(data: bytes) -> str:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _to_jpeg(image: Image.Image) -> bytes:
    image = ImageOps.exif_transpose(image)  # phone photos are often stored rotated
    if image.has_transparency_data:
        rgba = image.convert("RGBA")
        image = Image.new("RGB", rgba.size, "white")
        image.paste(rgba, mask=rgba.getchannel("A"))
    image = image.convert("RGB")
    image.thumbnail((MAX_IMAGE_SIDE, MAX_IMAGE_SIDE))
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=90)
    return buffer.getvalue()


def _run_ocr(
    image: Image.Image, label: str, claim_id: int | None, methods: set[str], warnings: list[str]
) -> str:
    result = ocr_image(_to_jpeg(image), claim_id)
    methods.add(result.method)
    if result.method == "failed":
        warnings.append(f"{label}: could not be read. {result.error}")
    elif result.method == "tesseract":
        warnings.append(f"{label}: read with the backup OCR. Please check it carefully.")
    return result.text


def _read_image(
    filename: str, data: bytes, claim_id: int | None, warnings: list[str]
) -> tuple[str, set[str]]:
    methods: set[str] = set()
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            text = _run_ocr(image, "Image", claim_id, methods, warnings)
    except (OSError, SyntaxError, Image.DecompressionBombError) as error:
        raise IngestError(f"{filename}: the image is damaged or cannot be opened.") from error
    return text, methods


def _read_pdf(
    filename: str, data: bytes, claim_id: int | None, warnings: list[str]
) -> tuple[str, set[str]]:
    try:
        pdf = pymupdf.open(stream=data, filetype="pdf")
    except Exception as error:  # PyMuPDF raises several unrelated types for bad files
        raise IngestError(f"{filename}: the PDF is damaged or cannot be opened.") from error

    methods: set[str] = set()
    pages: list[str] = []
    ocr_pages = 0
    with pdf:
        if pdf.needs_pass:
            raise IngestError(f"{filename}: the PDF is password protected.")
        for number, page in enumerate(pdf, start=1):
            text = page.get_text("text", sort=True).strip()
            if len(text) < MIN_PAGE_CHARS and (page.get_images() or page.get_drawings()):
                if ocr_pages == MAX_OCR_PAGES:
                    warnings.append(
                        f"Page {number} onward: scanned pages skipped (limit {MAX_OCR_PAGES})."
                    )
                if ocr_pages >= MAX_OCR_PAGES:
                    ocr_pages += 1
                    pages.append(text)
                    continue
                ocr_pages += 1
                pixmap = page.get_pixmap(dpi=OCR_DPI)
                image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)
                text = _run_ocr(image, f"Page {number}", claim_id, methods, warnings) or text
            pages.append(text)
    return "\n\n".join(pages), methods
