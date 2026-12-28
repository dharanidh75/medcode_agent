"""Extract one page at a time. Offsets refer to the exact stored raw_input."""

from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore
from time import monotonic

from PIL import Image, ImageOps
from pypdf import PdfReader
from pdf2image import convert_from_bytes
from pdf2image.exceptions import PDFInfoNotInstalledError, PDFPopplerTimeoutError
import pytesseract

from .config import settings
from .errors import ServiceError

FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP"}
_slots = BoundedSemaphore(settings.extraction_workers)


@dataclass(frozen=True)
class Page:
    number: int
    method: str
    start: int
    end: int


@dataclass(frozen=True)
class Document:
    text: str
    pages: tuple[Page, ...]

    def sources(self, span):
        return [
            {"page": p.number, "method": p.method}
            for p in self.pages
            if self.text.find(span, p.start, p.end) >= 0
        ]


def remaining(deadline):
    left = deadline - monotonic()
    if left <= 0:
        raise ServiceError(504, "Document extraction timed out")
    return min(left, settings.ocr_timeout)


def ocr(image, deadline):
    if image.width * image.height > settings.max_pixels:
        raise ServiceError(413, "Image too large")
    with ImageOps.exif_transpose(image) as oriented:
        if "A" in oriented.getbands() or "transparency" in oriented.info:
            with oriented.convert("RGBA") as rgba:
                base = Image.new("L", rgba.size, 255)
                base.paste(rgba.convert("L"), mask=rgba.getchannel("A"))
        else:
            base = oriented.convert("L")
        with base, ImageOps.autocontrast(base) as clean:
            if clean.getextrema()[0] == clean.getextrema()[1]:
                return ""
            try:
                return pytesseract.image_to_string(clean, timeout=remaining(deadline))
            except pytesseract.TesseractError:
                raise ServiceError(503, "OCR engine failed") from None
            except RuntimeError:
                raise ServiceError(504, "OCR timed out") from None


def pdf_pages(data, deadline, recognize):
    if not data.startswith(b"%PDF-"):
        raise ServiceError(415, "Expected a PDF document")
    reader = PdfReader(BytesIO(data))
    if reader.is_encrypted:
        raise ServiceError(400, "Unlock the PDF before uploading")
    if len(reader.pages) > settings.max_pages:
        raise ServiceError(413, "Too many pages")
    for number, page in enumerate(reader.pages, 1):
        remaining(deadline)
        native = (page.extract_text() or "").strip()
        # A page number or short header can conceal a full scanned sheet.
        resources = page.get("/Resources", {})
        if hasattr(resources, "get_object"):
            resources = resources.get_object()
        objects = resources.get("/XObject", {})
        if hasattr(objects, "get_object"):
            objects = objects.get_object()
        scanned = any(
            obj.get("/Subtype") == "/Image"
            and obj.get("/Width", 0) * obj.get("/Height", 0) >= settings.scan_pixels
            for obj in (ref.get_object() for ref in objects.values())
        )
        if native and not (scanned and len(native) < settings.scan_header_chars):
            yield native, "text"
            continue
        images = convert_from_bytes(
            data,
            first_page=number,
            last_page=number,
            size=settings.render_size,
            timeout=remaining(deadline),
        )
        if len(images) != 1:
            raise ServiceError(400, f"Could not render page {number}")
        with images[0] as image:
            yield recognize(image, deadline), "ocr"


def read_document(content, name, recognize=ocr):
    if not content or len(content) > settings.max_bytes:
        raise ServiceError(
            413 if content else 400, "Upload too large" if content else "Empty upload"
        )
    if not _slots.acquire(blocking=False):
        raise ServiceError(503, "Document processor busy. Retry shortly.")
    try:
        deadline = monotonic() + settings.document_timeout
        suffix = Path(name).suffix.lower()
        if suffix == ".pdf":
            parts = pdf_pages(content, deadline, recognize)
        elif suffix in FORMATS:
            with Image.open(BytesIO(content)) as image:
                if image.format != FORMATS[suffix] or getattr(
                    image, "is_animated", False
                ):
                    raise ServiceError(
                        415, "Expected a single image matching its extension"
                    )
                parts = [(recognize(image, deadline), "ocr")]
        elif suffix in (".txt", ".csv", ".md", ""):
            if content.startswith(b"%PDF-"):
                raise ServiceError(415, "Upload PDFs with a .pdf extension")
            parts = [(content.decode("utf-8-sig"), "text")]
        else:
            raise ServiceError(415, "Unsupported document type")
        pages = []
        lines = []
        start = 0
        for number, (raw, method) in enumerate(parts, 1):
            remaining(deadline)
            text = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
            if (
                not text
                or "\ufffd" in text
                or any(ord(c) < 32 and c not in "\n\t" for c in text)
            ):
                raise ServiceError(
                    400, f"Unreadable page {number}. Remove blank pages or rescan."
                )
            end = start + len(text)
            if end > settings.max_chars:
                raise ServiceError(413, "Document text too long")
            pages.append(Page(number, method, start, end))
            lines.append(text)
            start = end + 1
        if not pages:
            raise ServiceError(400, "Document has no pages")
        return Document("\n".join(lines), tuple(pages))
    except ServiceError:
        raise
    except (
        PDFInfoNotInstalledError,
        pytesseract.TesseractNotFoundError,
        FileNotFoundError,
    ):
        raise ServiceError(503, "Document processing tools unavailable") from None
    except PDFPopplerTimeoutError:
        raise ServiceError(504, "PDF rendering timed out") from None
    except Image.DecompressionBombError:
        raise ServiceError(413, "Image too large") from None
    except Exception:
        raise ServiceError(400, "Document extraction failed") from None
    finally:
        _slots.release()


def extract_document(content, name):
    return read_document(content, name).text
