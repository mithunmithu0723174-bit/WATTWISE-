# WattWise — 5-Slide Pitch Outline & 2-Minute Demo Script

> **North Star:** Lead with rupee savings (`₹/month`), payback period (`months`/`years`), and transparent math—zero black-box AI.
> All sample figures below are derived directly from [`data/sample_shop.csv`](../data/sample_shop.csv) (`1,559 kWh/month`) and [`data/tariffs.json`](../data/tariffs.json) (`Maharashtra MSEDCL LT-II (A)` approx. `₹10.11/kWh` combined energy + wheeling + `₹540/month` fixed = `~₹16,302/month` baseline before duty/FAC).

---

## Part 1: 5-Slide Pitch Outline

### Slide 1 — Hook & The ₹16,000/Month Kirana Problem
- **Headline:** *India's 1.2+ crore small shops overpay 15–30% on electricity every month because nobody shows them where each rupee goes.*
- **Key Points:**
  - Commercial LT tariffs (`₹7–₹13/kWh` + ToD peak surcharges) are 1.5–2× residential rates, yet small shopkeepers get one lump-sum monthly bill with zero appliance visibility.
  - A typical neighborhood grocery shop (`sample_shop.csv`: 3 freezers, bottle cooler, 1.5-ton AC, fans, lights, signage) burns **1,559 kWh/month (~₹16,302/month)**.
  - Existing solutions fail MSMEs: smart meters & industrial EMS cost ₹50k+, while generic LLM chatbots hallucinate savings numbers.

### Slide 2 — Introducing WattWise: Transparent Audit, Zero Black-Box AI
- **Headline:** *"Do X, save ₹Y/month" — every rupee backed by a formula a shopkeeper can check on a calculator.*
- **4-Step Workflow:**
  1. **Audit & Waste Detection:** Breaks down monthly kWh & `₹` per appliance and flags after-hours & peak-hour waste (`kWh = W × qty × hrs × 30 / 1000`).
  2. **Schedule Comparison:** Tests operational shifts (turning off signage/bottle cooler overnight, shifting water pump off ToD peak hours).
  3. **Solar + Battery Sizing:** Evaluates rooftop solar kW + battery backup ROI under flat and Time-of-Day (ToD) tariffs across Indian states.
  4. **Grounded Plain-Language Advice:** Optional free Gemini API (`ai/explain.py`) explains the computed numbers in simple shopkeeper language—and **explicitly forbids inventing numbers** (with instant offline template fallback).

### Slide 3 — Live Math Proof: ₹2,962/Month Efficiency + ₹3,822/Month Solar
- **Headline:** *Cut a kirana shop's bill by ~₹6,784/month (~42%) — starting with zero-cost and <1-month payback wins.*
- **Walkthrough Table (Sample Grocery Shop @ ₹10.11/kWh):**
  - **Smart timers on Glow-Sign Board (7h/day after-hours) & Bottle Cooler (6h overnight):** `85.2 kWh` → **Save ₹861/month** (₹700 cost, **< 1 mo payback**).
  - **Shut off stray closing loads (AC 0.5h, Tube Lights 1h, PC 1h):** `34.4 kWh` → **Save ₹347/month** (₹0 cost, **instant payback**).
  - **AC setpoint 24–25°C + filter cleaning (~15% duty reduction):** `63.1 kWh` → **Save ₹638/month** (₹0 cost, **instant payback**).
  - **Swap 4 × 40W tube lights → 18W LED battens:** `37.0 kWh` → **Save ₹374/month** (~₹1,000 cost, **2.7 mo payback**).
  - **Upgrade 4 × 75W fans → 28W BLDC fans:** `73.3 kWh` → **Save ₹741/month** (~₹12,000 cost, **16.2 mo payback**).
  - **Subtotal (Operations + Retrofits):** **Save ₹2,962/month (₹35,540/year)** on ~₹13,700 outlay (**4.6 months blended payback**).
  - **Add 3 kW Rooftop Solar (~378 kWh/month):** **Save ₹3,822/month** (~₹1.65L–₹1.80L capex, **~3.6–3.9 years simple payback**).

### Slide 4 — Built for Real Indian Shops & Team Architecture
- **Headline:** *Real Indian commercial tariffs, instant presets (Grocery, Café, Salon), and optional bill OCR.*
- **Architecture & Data Rigor:**
  - **Indian Commercial Tariffs (`data/tariffs.json`):** Flat + ToD commercial schedules with fixed charges and peak/off-peak windows for **Maharashtra (MSEDCL LT-II)**, **Karnataka (BESCOM LT-3)**, and **Tamil Nadu (TNPDCL LT-V)**, clearly marked approximate with regulator citations.
  - **Plug-and-Play Shop Presets:** 12-appliance Grocery Shop + Café + Salon CSVs on one shared 7-column DataFrame schema.
  - **Optional Bill Photo OCR (`ai/ocr.py`):** Reads units (`kWh`) and payable `₹` directly from a bill image via `pytesseract`, with graceful manual fallback.

### Slide 5 — Go-To-Market & Impact
- **Headline:** *Helping 10,000 small shops save ₹30+ crore/year — free audit tool, partner-funded retrofits & solar leads.*
- **Why We Win:**
  - **Zero hardware lock-in:** Works in 2 minutes from a single monthly bill and appliance checklist.
  - **Channel distribution:** Kirana associations, solar EPC installers, BLDC fan/LED distributors, and MSME NBFC lenders (who finance 4-month payback upgrades).
  - **Ask / Next Step:** Pilot with 25 neighborhood grocery shops, cafés, and salons in Bengaluru, Pune, and Chennai to validate meter-to-bill savings within 60 days.

---

## Part 2: 2-Minute Live Demo Script (~260 words, timed to 120 seconds)

> **Presenter Setup:** Open WattWise in Streamlit with **Sample Grocery Shop** (`data/sample_shop.csv`) and **Maharashtra — MSEDCL LT-II** (`data/tariffs.json`) ready to select.

**[0:00 – 0:20] Hook: Lead with ₹ Savings & Payback**
> "Meet Rajesh. He runs a neighborhood grocery shop in Maharashtra—two deep freezers, a chest freezer, a bottle cooler, a 1.5-ton AC, fans, and lights. His monthly electricity bill is over **₹16,300 for 1,559 units**.
> In two minutes, WattWise shows Rajesh how to cut **₹2,962 every month** on operations and cheap upgrades with a **4.6-month payback**—and **₹6,784/month total** if he adds a 3 kW solar setup paying back in under **4 years**."

**[0:20 – 0:45] Input & Transparent Breakdown (Tab 1)**
> "Rajesh doesn't need smart plugs or hardware. He uploads his bill photo—our optional OCR pulls units and rupee amount—picks **Maharashtra LT-II Commercial**, and loads the **Grocery Shop** preset.
> Immediately, WattWise shows the formula behind every watt: cooling and refrigeration drive **79% of his bill**, and **120 units a month** are pure after-hours waste—his glow-sign board runs 7 hours after closing, and his bottle cooler, AC, tube lights, and billing PC stay on past 10 PM."

**[0:45 – 1:15] Schedule Comparison & Prioritized Actions (Tabs 2 & 4)**
> "Next, we compare operating schedules and ToD peak windows. WattWise ranks every fix by rupee savings and payback:
> - **₹700 in smart timers** on the glow-sign and overnight bottle cooler saves **₹861/month**—paid back in **under 30 days**.
> - Turning off stray closing loads and setting the AC to 24°C saves **₹985/month at zero cost**.
> - Swapping 4 old 40W tube lights for 18W LEDs and 4 ceiling fans for BLDC adds another **₹1,115/month**."

**[1:15 – 1:45] Solar + Battery & Grounded AI Explanation (Tab 3 + AI Panel)**
> "On the Solar tab, a **3 kW rooftop system** generates roughly **378 units a month**, cutting another **₹3,822/month** with a **3.6-to-3.9-year simple payback**, and shows how battery storage shifts load out of Maharashtra's **+20% evening peak** window.
> Finally, our Gemini explanation panel turns these exact numbers into plain shopkeeper advice—with a strict prompt rule forbidding invented numbers, and an instant template fallback if there's no API key."

**[1:45 – 2:00] Close**
> "Same code, instant templates for **Cafés** and **Salons**, and three Indian state tariffs out of the box. Every action says *'Do X, save ₹Y/month'* with formulas you can verify yourself. Thank you!"
