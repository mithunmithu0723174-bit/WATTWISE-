"""Optional electricity bill OCR helper using pytesseract.

Extracts total units consumed (kWh/kVAh) and payable bill amount (₹) from an
uploaded Indian commercial electricity bill image. Handles missing OCR
dependencies or missing system Tesseract binaries gracefully so the Streamlit
app can always fall back to manual input.
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

# Ordered from highest specificity (explicit billed unit labels) to general unit tokens.
_UNIT_LABEL_PATTERNS = (
    re.compile(
        r"(?:total\s+)?(?:billed|net|energy|total)?\s*"
        r"(?:units?\s*consumed|consumption|billed\s*units|units\s*billed|total\s*units)"
        r"\s*[:=\-]?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:kwh|kvah|units?)?\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:kwh|kvah)\s*(?:consumed|billed|units)?\s*[:=\-]?\s*"
        r"(\d[\d,]*(?:\.\d{1,2})?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?<![₹/\-])(?<!-\s)(?<!rs\.\s)(?<!rs\s)(?<!inr\s)\b"
        r"(\d[\d,]*(?:\.\d{1,2})?)\s*(?:kwh|kvah|units?)\b(?!\s*/)",
        re.IGNORECASE,
    ),
)

_PRESENT_READING_RE = re.compile(
    r"(?:present|current|closing)\s*(?:meter\s*)?reading\s*[:=\-]?\s*(\d[\d,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
_PREVIOUS_READING_RE = re.compile(
    r"(?:previous|prev\.?|past|opening)\s*(?:meter\s*)?reading\s*[:=\-]?\s*(\d[\d,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)

# Ordered from highest specificity (explicit payable labels) to general ₹ values.
_AMOUNT_LABEL_PATTERNS = (
    re.compile(
        r"(?:total\s+amount\s+payable|net\s+amount\s+payable|amount\s+payable|"
        r"current\s+bill\s+amount|total\s+bill\s+amount|bill\s+amount|"
        r"total\s+payable|payable\s+amount|total\s+due|net\s+payable)"
        r"(?:\s+(?:before|on\s+or\s+before)\s+due\s+date)?\s*[:=\-]?\s*"
        r"(?:₹|rs\.?|inr)?\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:total|bill|payable|due)[^\n\r]{0,30}?"
        r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?",
        re.IGNORECASE,
    ),
)

_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*(\d[\d,]*(?:\.\d{1,2})?)\s*(?:/-)?(?!\s*/\s*(?:kwh|kvah|unit))",
    re.IGNORECASE,
)


def _to_float(raw: str) -> float | None:
    try:
        value = float(raw.replace(",", "").strip())
    except (ValueError, AttributeError):
        return None
    if value <= 0:
        return None
    return round(value, 2)


def _extract_units_from_text(text: str, warnings: list[str]) -> float | None:
    for pattern in _UNIT_LABEL_PATTERNS:
        for match in pattern.finditer(text):
            val = _to_float(match.group(1))
            # Filter out implausible 8+ digit consumer/meter IDs accidentally adjacent to text
            if val is not None and val <= 500_000:
                return val

    present_match = _PRESENT_READING_RE.search(text)
    prev_match = _PREVIOUS_READING_RE.search(text)
    if present_match and prev_match:
        present = _to_float(present_match.group(1))
        previous = _to_float(prev_match.group(1))
        if present is not None and previous is not None and present > previous:
            diff = round(present - previous, 2)
            if diff <= 500_000:
                warnings.append(
                    "Estimated units from difference between present and previous meter readings."
                )
                return diff
    return None


def _extract_amount_from_text(text: str) -> float | None:
    for pattern in _AMOUNT_LABEL_PATTERNS:
        for match in pattern.finditer(text):
            val = _to_float(match.group(1))
            if val is not None and val <= 10_000_000:
                return val

    # Fallback: pick the largest plausible ₹-prefixed number (not a per-kWh tariff rate)
    candidates: list[float] = []
    for match in _CURRENCY_AMOUNT_RE.finditer(text):
        val = _to_float(match.group(1))
        if val is not None and 20.0 <= val <= 10_000_000:
            candidates.append(val)
    return max(candidates) if candidates else None


def parse_bill_text(text: str) -> dict[str, Any]:
    """Extract `units_kwh` and `amount_inr` from raw OCR text of an electricity bill."""
    if not isinstance(text, str):
        raise TypeError("text must be a string.")

    cleaned = text.strip()
    warnings: list[str] = []
    if not cleaned:
        return {
            "units_kwh": None,
            "amount_inr": None,
            "raw_text": "",
            "confidence": "none",
            "warnings": ["No readable text found in bill."],
            "error": None,
        }

    units_kwh = _extract_units_from_text(cleaned, warnings)
    amount_inr = _extract_amount_from_text(cleaned)

    if units_kwh is None:
        warnings.append("Could not reliably detect billed units (kWh).")
    if amount_inr is None:
        warnings.append("Could not reliably detect payable bill amount (₹).")

    if units_kwh is not None and amount_inr is not None:
        confidence = "medium" if warnings else "high"
    elif units_kwh is not None or amount_inr is not None:
        confidence = "low"
    else:
        confidence = "none"

    return {
        "units_kwh": units_kwh,
        "amount_inr": amount_inr,
        "raw_text": cleaned,
        "confidence": confidence,
        "warnings": warnings,
        "error": None,
    }


def _load_pil_image(image_input: Any) -> Any:
    from PIL import Image, ImageOps  # type: ignore

    if isinstance(image_input, Image.Image):
        img = image_input
    elif isinstance(image_input, (str, Path)):
        img = Image.open(image_input)
    elif isinstance(image_input, (bytes, bytearray)):
        img = Image.open(io.BytesIO(image_input))
    elif hasattr(image_input, "read"):
        if hasattr(image_input, "seek"):
            try:
                image_input.seek(0)
            except Exception:
                pass
        raw_bytes = image_input.read()
        img = Image.open(io.BytesIO(raw_bytes))
    else:
        raise TypeError(
            "Unsupported image input. Pass a file path, bytes, UploadedFile, or PIL.Image."
        )

    gray = ImageOps.grayscale(img)
    contrasted = ImageOps.autocontrast(gray)
    # Upscale small/low-DPI phone screenshots so Tesseract reads digits more cleanly
    if contrasted.width < 1000:
        scale = 2
        contrasted = contrasted.resize(
            (contrasted.width * scale, contrasted.height * scale)
        )
    return contrasted


def extract_bill_data(
    image_input: Any,
    tesseract_cmd: str | None = None,
) -> dict[str, Any]:
    """Run pytesseract OCR on an uploaded bill image and extract units & ₹ amount.

    Args:
        image_input: Path (`str` / `Path`), raw `bytes`, file-like object
            (such as Streamlit's `UploadedFile`), or a `PIL.Image.Image`.
        tesseract_cmd: Optional path to the `tesseract` executable.

    Returns:
        Dictionary with `units_kwh`, `amount_inr`, `raw_text`, `confidence`,
        `warnings`, and `error`.
    """
    try:
        import pytesseract  # type: ignore
    except ImportError as exc:
        return {
            "units_kwh": None,
            "amount_inr": None,
            "raw_text": "",
            "confidence": "none",
            "warnings": [],
            "error": (
                f"OCR dependencies missing ({exc}). Install pytesseract and Pillow, "
                "or enter your monthly units and bill amount manually."
            ),
        }

    if tesseract_cmd:
        pytesseract.pytesseract.tesseract_cmd = tesseract_cmd

    try:
        prepared_image = _load_pil_image(image_input)
        raw_text = pytesseract.image_to_string(prepared_image, config="--psm 6")
    except pytesseract.TesseractNotFoundError:
        return {
            "units_kwh": None,
            "amount_inr": None,
            "raw_text": "",
            "confidence": "none",
            "warnings": [],
            "error": (
                "Tesseract OCR binary was not found on PATH. Install Tesseract OCR "
                "on your system or enter bill units and amount manually."
            ),
        }
    except Exception as exc:
        return {
            "units_kwh": None,
            "amount_inr": None,
            "raw_text": "",
            "confidence": "none",
            "warnings": [],
            "error": f"Failed to process bill image: {exc}",
        }

    return parse_bill_text(raw_text)


extract_units_and_amount = extract_bill_data
