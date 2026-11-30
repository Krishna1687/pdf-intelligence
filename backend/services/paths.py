"""One storage root; tests can use an isolated temporary directory."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STORAGE = Path(os.environ.get("PDF_INTELLIGENCE_STORAGE", ROOT / "storage")).resolve()
STORAGE.mkdir(parents=True, exist_ok=True)
