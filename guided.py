"""Expert-Guided Assessment: rules and file storage (no Streamlit, so it can be tested on its own).

Wording, call slots and upload limits follow "Credibility Assessment Web Forms Preview v1.8.html".
Files are kept on the server's disk in UPLOAD_DIR (default: an "uploads" folder next to the app), under a
random name; MySQL keeps only who owns each file and what it is called (table documents).
"""

from __future__ import annotations

import os
import secrets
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

UPLOAD_TYPES = ["pdf", "jpg", "jpeg", "png", "doc", "docx", "xls", "xlsx", "pptx"]
MAX_BYTES = 10 * 1024 * 1024  # 10 MB a file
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
    path.mkdir(parents=True, exist_ok=True)
    return path


def _path(stored_name: str) -> Path:
    if len(stored_name) != 64 or not all(c in "0123456789abcdef" for c in stored_name):
        raise ValueError("bad file name")  # only names made by save_file, so no path can be smuggled in
    return upload_dir() / stored_name


def check_upload(name: str, size: int) -> str | None:
    """None when the file can be kept, else the reason."""
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in UPLOAD_TYPES:
        return "PDF, JPG, PNG, Word, Excel or PowerPoint files only."
    if size > MAX_BYTES:
        return "Each file can be up to 10 MB."
    if size == 0:
        return "This file is empty."
    return None


def save_file(data: bytes) -> str:
    """Write the bytes under a new random name and return that name."""
    stored = secrets.token_hex(32)
    _path(stored).write_bytes(data)
    return stored


def read_file(stored_name: str) -> bytes:
    return _path(stored_name).read_bytes()


def delete_file(stored_name: str) -> None:
    try:
        _path(stored_name).unlink()
    except FileNotFoundError:
        pass
