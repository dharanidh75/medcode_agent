# Document checks

Use Python 3.12 from src/backend. Install the Tesseract executable with English data and Poppler utilities on the backend host. On Ubuntu the packages are tesseract-ocr, tesseract-ocr-eng and poppler-utils.

```sh
python -m pip install -r requirements.txt "Pillow>=10.1" "reportlab>=4"
python -m unittest discover -s tests
```

ReportLab generates synthetic test pages only. The mixed-page test runs real OCR with synthetic provider and database responses. No production credentials are required.

The application extracts native PDF text first. A blank text layer or a large raster with a short text header triggers page OCR. A dense native layer alongside a scanned region can still hide content. Always compare extracted evidence with the original before approval. A blank or unreadable page rejects the entire upload.

Page numbers are one-based. Start and end are Python character offsets in raw_input, with end excluded. Repeated evidence lists all matching pages. Both the page map and source references use existing JSON fields. Existing records without page metadata remain readable.

Limit multipart requests at the reverse proxy as well. The app checks file size after multipart parsing. OCR and rendering have per-operation timeouts, with a shared budget checked between pages. Native PDF parsing is in a worker thread and needs host resource limits.
