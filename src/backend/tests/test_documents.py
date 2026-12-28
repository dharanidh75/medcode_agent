"""Only generated fixtures. Real Poppler and Tesseract run in the mixed PDF case."""

from io import BytesIO
from unittest import TestCase
from unittest.mock import patch, AsyncMock
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from fastapi.testclient import TestClient
from main import app
from app.controllers import service
from app.documents import read_document, extract_document
from app.errors import ServiceError
from app.config import settings
from app.schemas import Extraction, Match
from app.services import CodingService


def scan():
    image = Image.new("RGB", (1200, 600), "white")
    draw = ImageDraw.Draw(image)
    for y, text in enumerate(("SAMPLE DOCUMENT", "TEST RECORD", "SECOND PAGE")):
        draw.text(
            (110, 80 + 120 * y),
            text,
            fill="black",
            font=ImageFont.load_default(size=64),
        )
    return image


def pdf(blank=False):
    buffer = BytesIO()
    canvas = Canvas(buffer, pagesize=(600, 420))
    canvas.drawString(50, 300, "First page sample")
    canvas.showPage()
    if not blank:
        canvas.drawString(50, 390, "Page 2")
        with scan() as image:
            canvas.drawImage(ImageReader(image), 0, 50, width=600, height=300)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()


class Documents(TestCase):
    def test_plain(self):
        self.assertEqual(extract_document(b"\xef\xbb\xbfA\r\nB", "input.md"), "A\nB")

    def test_limits_and_type(self):
        for data, name, status in [
            (b"%PDF-", "test.txt", 415),
            (b"secret", "test.pdf", 415),
            (b"\0binary", "record.txt", 400),
            (b"x" * (settings.max_chars + 1), "a.csv", 413),
            (b"x" * (settings.max_bytes + 1), "a.txt", 413),
        ]:
            with self.assertRaises(ServiceError) as caught:
                read_document(data, name)
            self.assertEqual(caught.exception.status, status)
            self.assertNotIn("secret", str(caught.exception))

    def test_image_validation(self):
        out = BytesIO()
        with scan() as image:
            image.save(out, "PNG")
        with self.assertRaises(ServiceError) as error:
            read_document(out.getvalue(), "wrong.jpg")
        self.assertEqual(error.exception.status, 415)
        with patch(
            "app.documents.pytesseract.image_to_string",
            side_effect=RuntimeError("private"),
        ):
            with self.assertRaises(ServiceError) as error:
                read_document(out.getvalue(), "sample.png")
            self.assertEqual(error.exception.status, 504)
            self.assertNotIn("private", str(error.exception))

    def test_duplicate_evidence(self):
        doc = read_document(pdf(), "mixed.pdf", lambda *_: "First page sample")
        self.assertEqual([s["page"] for s in doc.sources("sample")], [1, 2])
        self.assertEqual(doc.sources("sample\nFirst"), [])

    def test_partial_failure_never_submitted(self):
        coding = AsyncMock()
        with patch.dict(app.dependency_overrides, {service: lambda: coding}):
            response = TestClient(app).post(
                "/upload", files={"file": ("blank.pdf", pdf(True))}
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("page 2", response.json()["detail"])
        coding.submit.assert_not_awaited()

    def test_real_mixed_upload(self):
        repo, providers = AsyncMock(), AsyncMock()
        repo.create.return_value = "fixture"

        async def extract(text):
            return Extraction(
                diagnoses=[dict(term="TEST", source_span="TEST RECORD")],
                procedures=[],
                medications=[],
                symptoms=[],
                negated_findings=[],
            )

        providers.extract.side_effect = extract
        providers.search.return_value = [
            Match(
                concept="TEST RECORD (Concept: TEST)",
                matched_code="FIXTURE",
                matched_description="Synthetic",
                confidence_score=0.5,
                candidates=[],
            )
        ]
        coding = CodingService(repo, providers)
        with patch.dict(app.dependency_overrides, {service: lambda: coding}):
            response = TestClient(app).post(
                "/upload", files={"file": ("mixed.pdf", pdf())}
            )
        self.assertEqual(response.status_code, 200, response.text)
        raw = repo.create.await_args.args[0]
        self.assertIn("TEST RECORD", raw)
        saved = repo.update.await_args.kwargs
        self.assertEqual(saved["status"], "done")
        pages = saved["structured_text"]["pages"]
        self.assertEqual([p["method"] for p in pages], ["text", "ocr"])
        self.assertEqual(raw[: pages[0]["end"]], "First page sample")
        self.assertEqual(saved["results"][0]["sources"], [{"page": 2, "method": "ocr"}])
