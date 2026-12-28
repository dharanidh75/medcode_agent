import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[1] / ".env")


@dataclass(frozen=True)
class Settings:
    database: str = os.getenv("SUPABASE_URL", "").rstrip("/")
    key: str = field(default=os.getenv("SUPABASE_KEY", ""), repr=False)
    model_url: str = os.getenv("LOCAL_MODEL_SERVICE_URL", "").rstrip("/")
    groq_key: str = field(default=os.getenv("GROQ_API_KEY", ""), repr=False)
    model: str = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")
    origins: tuple[str, ...] = tuple(
        x.strip().rstrip("/")
        for x in os.getenv(
            "CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
        ).split(",")
        if x.strip() and x.strip() != "*"
    )
    max_bytes: int = 10 * 1024 * 1024
    max_pages: int = 40
    max_chars: int = 80000
    max_pixels: int = 24_000_000
    render_size: int = 2200
    scan_pixels: int = 300_000
    scan_header_chars: int = 120
    ocr_timeout: int = 30
    document_timeout: int = 120
    extraction_workers: int = 2
    extraction_chars: int = 12000
    extraction_tokens: int = 4096
    max_mentions: int = 256
    provider_attempts: int = 3
    retry_delay: float = 0.25
    job_timeout: int = 300


settings = Settings()
