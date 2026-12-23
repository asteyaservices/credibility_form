"""Expert-Guided Assessment: rules and file storage (no Streamlit, so it can be tested on its own).

Wording, call slots and upload limits follow "Credibility Assessment Web Forms Preview v1.8.html".
Files are kept on the server's disk in UPLOAD_DIR (default: an "uploads" folder next to the app), under a
random name; MySQL keeps only who owns each file and what it is called (table documents).
"""

from __future__ import annotations

import io
import os
import re
import secrets
import zipfile
from datetime import date, timedelta
from pathlib import Path

NAME = "Expert-Guided Assessment"
ABOUT = ("An Asteya expert works through the assessment with you, checks your documents, prepares a gap analysis "
         "and helps you close the gaps over a one-year plan.")
LEAD = "Work with an Asteya expert from first check to closed gaps."
STEPS = [
    "An expert goes through the Detailed diagnostic with you.",
    "You upload documents for each parameter and the expert checks them.",
    "You receive a gap analysis and a one-year plan.",
    "The expert works with your organisation through the year to close the gaps.",
]

# One-hour slots for the first call with an expert, 10 am to 5 pm, with 1 to 2 pm kept for lunch
SLOTS = ["10:00 am to 11:00 am", "11:00 am to 12:00 pm", "12:00 pm to 1:00 pm", "2:00 pm to 3:00 pm",
         "3:00 pm to 4:00 pm", "4:00 pm to 5:00 pm"]
OPEN = ("interested", "accepted")  # a request in either state is "open": one at a time per NGO

# Modern formats only: the old .doc/.xls formats can carry macros, and so can .docm/.xlsm (never accepted)
UPLOAD_TYPES = ["pdf", "jpg", "jpeg", "png", "docx", "xlsx", "pptx"]
MAX_BYTES = 10 * 1024 * 1024  # 10 MB a file
MAX_FILES = 300                     # per organisation
MAX_TOTAL_BYTES = 500 * 1024 * 1024  # 500 MB per organisation
_OFFICE_DIR = {"docx": "word/", "xlsx": "xl/", "pptx": "ppt/"}
REPORT_TITLES = ["Gap analysis", "One-year plan", "Progress report", "Other report"]


def slot_range(today: date) -> tuple[date, date]:
    """Calls can be booked from tomorrow up to 60 days ahead."""
    return today + timedelta(days=1), today + timedelta(days=60)


def show(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def check_slot(day: date | None, slot: str | None, today: date) -> str | None:
    """None when the date and slot can be booked, else what to fix (v1.8 Engine.checkSlot)."""
    if day is None:
        return "Choose a date."
    a, b = slot_range(today)
    if day < a or day > b:
        return f"Choose a date from {show(a)} to {show(b)}."
    if day.weekday() >= 5:
        return "Calls are Monday to Friday. Please choose another date."
    return None if slot in SLOTS else "Choose a time slot."


def size_text(n: int) -> str:
    return f"{max(1, round(n / 1024))} KB" if n < 1048576 else f"{n / 1048576:.1f} MB"


# ---------- Files on disk ----------

def upload_dir() -> Path:
    path = Path(os.getenv("UPLOAD_DIR") or Path(__file__).resolve().parent / "uploads")
    path.mkdir(mode=0o750, parents=True, exist_ok=True)
    return path


def _path(stored_name: str) -> Path:
    if len(stored_name) != 64 or not all(c in "0123456789abcdef" for c in stored_name):
        raise ValueError("bad file name")  # only names made by save_file, so no path can be smuggled in
    return upload_dir() / stored_name


def safe_name(name: str) -> str:
    """The file name as shown and offered for download: no folders, control characters or quotes, at most
    120 characters (the extension is kept)."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f\"<>|:*?]", "", base).strip(" .") or "document"
    if len(base) > 120:
        stem, dot, ext = base.rpartition(".")
        base = (stem[: 119 - len(ext)] + "." + ext) if dot and len(ext) <= 5 else base[:120]
    return base


def _looks_like(ext: str, data: bytes) -> bool:
    """Does the content match the extension? (The browser's word for the file type cannot be trusted.)"""
    if ext == "pdf":
        return data[:1024].lstrip().startswith(b"%PDF-")
    if ext == "png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if ext in ("jpg", "jpeg"):
        return data.startswith(b"\xff\xd8\xff")
    if ext in _OFFICE_DIR:
        if not data.startswith(b"PK\x03\x04"):
            return False
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except (zipfile.BadZipFile, ValueError):
            return False
        lower = [n.lower() for n in names]
        return ("[content_types].xml" in lower and any(n.startswith(_OFFICE_DIR[ext]) for n in lower)
                and not any(n.endswith("vbaproject.bin") for n in lower))  # no macros
    return False


def check_upload(name: str, data: bytes) -> str | None:
    """None when the file can be kept, else the reason."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in UPLOAD_TYPES:
        return "PDF, JPG, PNG, Word (.docx), Excel (.xlsx) or PowerPoint (.pptx) files only."
    if len(data) > MAX_BYTES:
        return "Each file can be up to 10 MB."
    if not data:
        return "This file is empty."
    if not _looks_like(ext, data):
        return f"This file is not a real .{ext} file (or it contains macros), so it was not kept."
    return None


def quota_problem(existing: list[dict], new_sizes: list[int]) -> str | None:
    """None if these new files fit within the organisation's limits."""
    if len(existing) + len(new_sizes) > MAX_FILES:
        return f"You can keep up to {MAX_FILES} documents. Remove some first."
    if sum(d["size"] for d in existing) + sum(new_sizes) > MAX_TOTAL_BYTES:
        return "Your documents together can be up to 500 MB. Remove some first."
    return None


def save_file(data: bytes) -> str:
    """Write the bytes under a new random name and return that name."""
    stored = secrets.token_hex(32)
    path = _path(stored)
    path.write_bytes(data)
    try:
        os.chmod(path, 0o640)  # owner read/write, group read, nobody else (no effect on Windows)
    except OSError:
        pass
    return stored


def read_file(stored_name: str) -> bytes:
    return _path(stored_name).read_bytes()


def delete_file(stored_name: str) -> None:
    try:
        _path(stored_name).unlink()
    except FileNotFoundError:
        pass
