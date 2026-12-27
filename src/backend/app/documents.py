from io import BytesIO
from pathlib import Path
from .config import settings
from .errors import ServiceError


def ocr(image):
    import pytesseract

    if image.width * image.height > 24000000:
        raise ServiceError(413, "Image too large")
    return pytesseract.image_to_string(image, timeout=30)


def extract_document(content, name):
    suffix = Path(name).suffix.lower()
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(BytesIO(content))
            if len(reader.pages) > settings.max_pages:
                raise ServiceError(413, "Too many pages")
            lines = []
            for i, page in enumerate(reader.pages, 1):
                part = page.extract_text() or ""
                if not part.strip():
                    from pdf2image import convert_from_bytes

                    images = convert_from_bytes(
                        content, first_page=i, last_page=i, size=2200, timeout=30
                    )
                    with images[0] as image:
                        part = ocr(image)
                lines.append(part)
            text = "\n".join(lines)
        elif suffix in (".jpg", ".jpeg", ".png", ".webp"):
            from PIL import Image

            with Image.open(BytesIO(content)) as image:
                text = ocr(image)
        elif suffix in (".txt", ".md", ".csv", ""):
            text = content.decode("utf-8-sig")
        else:
            raise ServiceError(415, "Unsupported document type")
    except ServiceError:
        raise
    except Exception:
        raise ServiceError(400, "Document extraction failed") from None
    if not text.strip() or "\x00" in text:
        raise ServiceError(400, "No readable text")
    if len(text) > settings.max_chars:
        raise ServiceError(413, "Document text too long")
    return text
