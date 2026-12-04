# WattWise — Transparent Shop Electricity Audit & Savings Advisor (₹)

**WattWise** is a Streamlit app designed to help small shops in India (grocery/kirana stores, cafés, salons) cut monthly electricity bills with **transparent, verifiable formulas—no black-box AI**.

Users enter their monthly electricity bill, commercial tariff, operating hours, and appliance list. WattWise:
1. Estimates per-appliance kWh and ₹ cost and detects after-hours / equipment waste.
2. Compares operating schedules (including Time-of-Day peak/off-peak shifts).
3. Evaluates rooftop solar + battery sizing and payback period.
4. Outputs prioritized actions (`"Do X, save ₹Y/month"`) with exact formulas, plus optional plain-language explanations via Gemini (`google-genai`) with automatic template fallback.

---

## Repository Contents (Data, AI & Docs Track)

| Path | Purpose |
| :--- | :--- |
| [`data/sample_shop.csv`](data/sample_shop.csv) | 12-appliance small Indian grocery shop preset (`1,559 kWh/month` baseline) |
| [`data/sample_cafe.csv`](data/sample_cafe.csv) | 12-appliance neighborhood café preset (`2,165 kWh/month` baseline) |
| [`data/sample_salon.csv`](data/sample_salon.csv) | 12-appliance unisex hair & beauty salon preset (`1,587 kWh/month` baseline) |
| [`data/tariffs.json`](data/tariffs.json) | Approximate flat & Time-of-Day (ToD) LT commercial tariffs for **Maharashtra (MSEDCL)**, **Karnataka (BESCOM)**, and **Tamil Nadu (TNPDCL/TANGEDCO)** with official source citations |
| [`ai/explain.py`](ai/explain.py) | `explain(results_dict)` calling the Gemini API (`google-genai`) with strict no-invented-numbers grounding and automatic template fallback |
| [`ai/ocr.py`](ai/ocr.py) | Optional `extract_bill_data(...)` / `parse_bill_text(...)` helper using `pytesseract` to read units (`kWh`) and payable `₹` amount from bill photos |
| [`docs/pitch_and_demo.md`](docs/pitch_and_demo.md) | 5-slide pitch outline + timed 2-minute demo script leading with ₹ savings and payback |
| [`requirements.txt`](requirements.txt) | Shared Python dependencies across core engine, solar, UI, and AI/OCR |

*(Solar sizing is implemented in [`calc/solar.py`](calc/solar.py); the remaining parallel tracks—core calculation engine and Streamlit UI `app.py`—integrate with the schemas and functions documented below.)*

---

## Quickstart

### 1. Create a virtual environment & install dependencies

```bash
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Optional: Configure Gemini API Key (Free Tier)

`ai/explain.py` works **with or without an API key**:
- **With `GEMINI_API_KEY` (or `GOOGLE_API_KEY`)**: calls `google-genai` (`gemini-4-hydrogen` by default, configurable via `GEMINI_MODEL`) to generate friendly shopkeeper advice using **only** the computed numbers in `results_dict`. Copy `.env.example` to `.env` to configure keys locally without committing secrets.
- **Without an API key** (or if offline / quota-exceeded): automatically falls back to `template_explain(results_dict)` with identical numerical fidelity.

```bash
# Windows PowerShell
$env:GEMINI_API_KEY="your-free-gemini-api-key"

# macOS/Linux
export GEMINI_API_KEY="your-free-gemini-api-key"
```

### 3. Optional: Install System Tesseract Binary (for Bill Photo OCR)

`ai/ocr.py` uses `pytesseract`, which requires the system `tesseract` executable:
- **Windows:** Install from UB Mannheim Tesseract releases and ensure `tesseract.exe` is on `PATH` (or pass `tesseract_cmd=...`).
- **Ubuntu/Debian:** `sudo apt-get install tesseract-ocr`
- **macOS:** `brew install tesseract`

If Tesseract is not installed, `extract_bill_data(...)` returns a structured error message without crashing so the UI can fall back to manual entry.

---

## Shared Schemas & Integration Contracts

### 1. Appliance CSV / DataFrame Schema (`data/sample_*.csv`)

Every sample CSV and user-uploaded appliance table uses these exact **7 columns**:

| Column | Type | Meaning & Invariants |
| :--- | :--- | :--- |
| `name` | `str` | Appliance label (e.g., `Deep Freezer 1 (Ice Cream 300L)`) |
| `watts` | `float` | Effective running power draw **per unit** in Watts (`> 0`) |
| `qty` | `int` | Number of identical units (`>= 1`) |
| `hours_per_day` | `float` | Total daily operating hours (`0 <= hours_per_day <= 24`) |
| `peak_hours` | `float` | Subset of daily hours falling in the utility peak window |
| `after_hours` | `float` | Subset of daily hours running after shop closing time |
| `category` | `str` | Grouping tag (`Refrigeration`, `Cooling`, `Lighting`, `Signage`, `IT & Billing`, `Utility`, `Kitchen`, `Salon`) |

All sample presets maintain `0 <= peak_hours + after_hours <= hours_per_day <= 24` so engine formulas remain clean and non-negative:

$$\text{Monthly kWh} = \frac{\text{watts} \times \text{qty} \times \text{hours\_per\_day} \times 30}{1000}$$

### 2. Commercial Tariffs Schema (`data/tariffs.json`)

- Covers **Maharashtra (`maharashtra`)**, **Karnataka (`karnataka`)**, and **Tamil Nadu (`tamil_nadu`)** under `states`.
- Each state contains both **`flat`** and **`tod`** (Time-of-Day) tariff objects with:
  - `energy_charge_inr_per_kwh` / `base_energy_inr_per_kwh`
  - `fixed_charge_inr` and `fixed_charge_basis` (`per_month_connection` or `per_kw_per_month`)
  - `peak_hours`, `off_peak_hours`, `normal_hours`, `peak_rate_inr_per_kwh`, `off_peak_rate_inr_per_kwh`, and granular 24-hour `slots`
  - `is_approximate: true`, `statutory_levies_note`, and official `sources` links (`mahadiscom.in`, `merc.gov.in`, `bescom.karnataka.gov.in`, `kerc.karnataka.gov.in`, `tnpdcl.org`, `tnerc.gov.in`).

> **Note:** All tariff rates in `data/tariffs.json` are marked as **approximate** reference figures; actual bills also include state electricity duty, fuel adjustment charges (FAC/FPPCA), and sanctioned-load slabs.

### 3. Plain-Language Explanation (`ai/explain.py`)

```python
from ai.explain import explain, explain_with_metadata

advice_markdown = explain(results_dict)
# Optional diagnostics: {"text": ..., "source": "gemini" | "template", "model": ..., "fallback_reason": ...}
meta = explain_with_metadata(results_dict)
```

- Supports flexible result keys from parallel teammates (`monthly_bill_inr`, `monthly_kwh`, `effective_rate_inr`, `waste_kwh`, `waste_cost_inr`, `top_appliances`, `actions`, `schedule_comparison`, `solar`).
- Prompt explicitly forbids inventing or extrapolating numbers outside `results_dict`.

### 4. Bill OCR (`ai/ocr.py`)

```python
from ai.ocr import extract_bill_data, parse_bill_text

ocr_result = extract_bill_data(uploaded_file)
# Returns: {"units_kwh": float | None, "amount_inr": float | None,
#           "raw_text": str, "confidence": str, "warnings": list[str], "error": str | None}
```

---

## Pitch & Demo

See [`docs/pitch_and_demo.md`](docs/pitch_and_demo.md) for the complete **5-slide pitch outline** and **timed 2-minute live demo script** leading with rupee savings (`₹2,962/month` efficiency + `₹3,822/month` 3 kW solar) and payback periods (`< 1 month` for smart timers, `4.6 months` blended efficiency payback, `3.6–3.9 years` for solar).
