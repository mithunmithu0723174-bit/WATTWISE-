"""Verification tests for WattWise data files, tariffs, AI explain, and OCR."""

from __future__ import annotations

import csv
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai.explain import build_prompt, explain, explain_with_metadata, template_explain
from ai.ocr import extract_bill_data, parse_bill_text

EXPECTED_COLUMNS = [
    "name",
    "watts",
    "qty",
    "hours_per_day",
    "peak_hours",
    "after_hours",
    "category",
]


class TestSampleCSVs(unittest.TestCase):
    def _load_csv(self, filename: str) -> list[dict[str, str]]:
        path = ROOT / "data" / filename
        self.assertTrue(path.is_file(), f"Missing {path}")
        with path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            self.assertEqual(reader.fieldnames, EXPECTED_COLUMNS)
            rows = list(reader)
        self.assertGreater(len(rows), 0)
        return rows

    def _assert_valid_rows(self, rows: list[dict[str, str]]) -> float:
        total_kwh = 0.0
        for row in rows:
            name = row["name"].strip()
            self.assertTrue(name)
            self.assertTrue(row["category"].strip())
            watts = float(row["watts"])
            qty = int(row["qty"])
            hours = float(row["hours_per_day"])
            peak = float(row["peak_hours"])
            after = float(row["after_hours"])

            self.assertGreater(watts, 0, name)
            self.assertGreaterEqual(qty, 1, name)
            self.assertGreaterEqual(hours, 0, name)
            self.assertLessEqual(hours, 24, name)
            self.assertGreaterEqual(peak, 0, name)
            self.assertGreaterEqual(after, 0, name)
            self.assertLessEqual(peak + after, hours + 1e-9, name)

            total_kwh += (watts * qty * hours * 30.0) / 1000.0
        return total_kwh

    def test_sample_shop_12_appliances_and_baseline(self) -> None:
        rows = self._load_csv("sample_shop.csv")
        self.assertEqual(len(rows), 12)
        total_kwh = self._assert_valid_rows(rows)
        self.assertAlmostEqual(total_kwh, 1559.055, places=2)

        names_lower = " | ".join(r["name"].lower() for r in rows)
        self.assertGreaterEqual(names_lower.count("deep freezer"), 2)
        self.assertIn("chest freezer", names_lower)
        self.assertIn("bottle cooler", names_lower)
        self.assertIn("1.5-ton", names_lower)
        self.assertIn("ceiling fan", names_lower)
        self.assertIn("led", names_lower)
        self.assertIn("tube light", names_lower)
        self.assertIn("billing pc", names_lower)
        self.assertIn("water pump", names_lower)
        self.assertIn("sign", names_lower)

    def test_sample_cafe_and_salon_valid(self) -> None:
        cafe_rows = self._load_csv("sample_cafe.csv")
        cafe_kwh = self._assert_valid_rows(cafe_rows)
        self.assertAlmostEqual(cafe_kwh, 2165.4, places=2)

        salon_rows = self._load_csv("sample_salon.csv")
        salon_kwh = self._assert_valid_rows(salon_rows)
        self.assertAlmostEqual(salon_kwh, 1587.15, places=2)


class TestTariffsJson(unittest.TestCase):
    def test_tariffs_structure_approximate_and_citations(self) -> None:
        path = ROOT / "data" / "tariffs.json"
        self.assertTrue(path.is_file())
        data = json.loads(path.read_text(encoding="utf-8"))

        self.assertTrue(data["is_approximate"])
        self.assertEqual(data["currency"], "INR")
        states = data["states"]
        self.assertEqual(set(states.keys()), {"maharashtra", "karnataka", "tamil_nadu"})

        for state_key, state in states.items():
            self.assertGreaterEqual(len(state["sources"]), 2, state_key)
            for src in state["sources"]:
                self.assertTrue(src["title"].strip())
                self.assertTrue(src["url"].startswith("https://"), src["url"])

            flat = state["flat"]
            self.assertGreater(flat["energy_charge_inr_per_kwh"], 0)
            self.assertGreater(flat["fixed_charge_inr"], 0)

            if state_key == "karnataka":
                # Verified KERC LT-3(a): ToD does NOT apply to LT-3(a) commercial shops
                self.assertFalse(state["is_approximate"])
                self.assertFalse(flat["is_approximate"])
                self.assertFalse(state["tod_applicable"])
                self.assertFalse(state["gruha_jyothi_applicable_to_shops"])
                self.assertIn("lt3a_by_fy", state)
                self.assertEqual(set(state["escoms"].keys()), {"BESCOM", "MESCOM", "CESC", "HESCOM", "GESCOM"})
            else:
                self.assertTrue(state["is_approximate"], state_key)
                self.assertTrue(flat["is_approximate"], state_key)
                tod = state["tod"]
                self.assertTrue(tod["is_approximate"], state_key)
                self.assertGreater(tod["base_energy_inr_per_kwh"], 0)
                self.assertGreater(tod["fixed_charge_inr"], 0)
                self.assertGreater(len(tod["peak_hours"]), 0)
                self.assertGreater(len(tod["off_peak_hours"]), 0)
                total_slot_hours = sum(slot["hours"] for slot in tod["slots"])
                self.assertEqual(total_slot_hours, 24, state_key)


class TestExplainModule(unittest.TestCase):
    SAMPLE_RESULTS = {
        "shop_name": "Rajesh Kirana Store",
        "state": "Maharashtra",
        "tariff_label": "MSEDCL LT-II (A)",
        "monthly_bill_inr": 16302,
        "monthly_kwh": 1559.1,
        "effective_rate_inr": 10.11,
        "waste_kwh": 119.55,
        "waste_cost_inr": 1208.65,
        "total_savings_inr_per_month": 2962,
        "total_savings_kwh_per_month": 292.9,
        "top_appliances": [
            {"name": "1.5-Ton Split AC", "monthly_kwh": 445.5, "monthly_cost_inr": 4504},
            {"name": "Deep Freezer 2", "monthly_kwh": 201.6, "monthly_cost_inr": 2038},
        ],
        "actions": [
            {
                "title": "Put Glow-Sign Board & Bottle Cooler on night timers",
                "savings_inr_per_month": 861,
                "savings_kwh_per_month": 85.2,
                "cost_inr": 700,
                "payback_months": 0.8,
            }
        ],
        "schedule_comparison": {
            "current_cost_inr": 16302,
            "optimized_cost_inr": 13340,
            "monthly_savings_inr": 2962,
        },
        "solar": {
            "system_kw": 3,
            "battery_kwh": 5,
            "monthly_generation_kwh": 378,
            "monthly_savings_inr": 3822,
            "net_cost_inr": 170000,
            "payback_years": 3.7,
        },
    }

    def test_prompt_forbids_inventing_numbers(self) -> None:
        prompt = build_prompt(self.SAMPLE_RESULTS)
        self.assertIn("NEVER invent", prompt)
        self.assertIn("ONLY", prompt)
        self.assertIn("16302", prompt)
        self.assertIn("861", prompt)

    def test_template_fallback_without_api_key(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=True):
            meta = explain_with_metadata(self.SAMPLE_RESULTS, api_key="")
        self.assertEqual(meta["source"], "template")
        self.assertEqual(meta["fallback_reason"], "missing_api_key")
        text = meta["text"]
        self.assertIn("₹16,302", text)
        self.assertIn("₹2,962/month", text)
        self.assertIn("₹861/month", text)
        self.assertIn("3 kW", text)
        self.assertIn("3.7 years", text)

    def test_empty_and_invalid_inputs(self) -> None:
        import ai.explain
        import ai.ocr

        self.assertIs(ai.explain.explain, explain)
        self.assertIs(ai.ocr.extract_bill_data, extract_bill_data)
        msg = explain({})
        self.assertIn("No audit results", msg)
        with self.assertRaises(TypeError):
            explain(["not", "a", "dict"])  # type: ignore[arg-type]

    def test_template_supports_calc_solar_keys(self) -> None:
        text = template_explain(
            {
                "solar": {
                    "system_kwp": 3.5,
                    "battery_kwh": 4.0,
                    "estimated_monthly_generation_kwh": 472.5,
                    "annual_savings_inr": 45000,
                    "upfront_cost_inr": 252500,
                    "payback_years": 5.61,
                }
            }
        )
        self.assertIn("3.5 kW", text)
        self.assertIn("4 kWh", text)
        self.assertIn("472.5 kWh/month", text)
        self.assertIn("₹45,000/year", text)
        self.assertIn("₹252,500", text)
        self.assertIn("5.61 years", text)

    def test_gemini_call_and_error_fallback(self) -> None:
        fake_interaction = types.SimpleNamespace(
            output_text="Save ₹2,962/month starting with ₹861/month from timers."
        )
        fake_client = mock.MagicMock()
        fake_client.interactions.create.return_value = fake_interaction

        fake_genai = types.ModuleType("google.genai")
        fake_genai.Client = mock.MagicMock(return_value=fake_client)

        fake_google = types.ModuleType("google")
        fake_google.genai = fake_genai

        with mock.patch.dict(
            sys.modules, {"google": fake_google, "google.genai": fake_genai}
        ):
            meta = explain_with_metadata(self.SAMPLE_RESULTS, api_key="test-key-123")
            self.assertEqual(meta["source"], "gemini")
            self.assertIn("₹2,962/month", meta["text"])
            fake_genai.Client.assert_called_once_with(api_key="test-key-123")

            # Now test graceful fallback if Gemini API errors out
            fake_client.interactions.create.side_effect = RuntimeError("quota exceeded")
            fallback_meta = explain_with_metadata(
                self.SAMPLE_RESULTS, api_key="test-key-123"
            )
            self.assertEqual(fallback_meta["source"], "template")
            self.assertIn("gemini_api_error", fallback_meta["fallback_reason"])
            self.assertIn("₹16,302", fallback_meta["text"])


class TestOcrModule(unittest.TestCase):
    def test_parse_msedcl_style_bill(self) -> None:
        sample_text = """
        MAHARASHTRA STATE ELECTRICITY DISTRIBUTION CO. LTD.
        Consumer No: 170045678912
        Bill Date: 04/12/2026
        Tariff: LT-II(A) Commercial
        Units Consumed : 1,559 kWh
        Energy Charge @ Rs. 8.51/kWh
        Total Amount Payable before Due Date : Rs. 16,302.50
        """
        res = parse_bill_text(sample_text)
        self.assertEqual(res["units_kwh"], 1559.0)
        self.assertEqual(res["amount_inr"], 16302.5)
        self.assertEqual(res["confidence"], "high")
        self.assertIsNone(res["error"])

    def test_parse_tangedco_style_bill_with_slab_table(self) -> None:
        sample_text = """
        TNPDCL / TANGEDCO LT-V COMMERCIAL BILL
        Service No: 09-412-004-112
        Tariff Slab: 0 - 100 units Rs. 6.65/unit, >100 units Rs. 10.45/unit
        Total Consumption : 842 Units
        Net Amount Payable : ₹9,240/-
        """
        res = parse_bill_text(sample_text)
        self.assertEqual(res["units_kwh"], 842.0)
        self.assertEqual(res["amount_inr"], 9240.0)

    def test_parse_slab_range_not_mistaken_for_billed_units(self) -> None:
        sample_text = """
        Slab: 0 - 100 units @ Rs. 6.65/unit
        Billed: 420 kWh
        Payable: Rs. 4,500
        """
        res = parse_bill_text(sample_text)
        self.assertEqual(res["units_kwh"], 420.0)
        self.assertEqual(res["amount_inr"], 4500.0)

    def test_parse_meter_reading_fallback(self) -> None:
        sample_text = """
        BESCOM LT-3 COMMERCIAL
        Previous Reading : 14200
        Present Reading  : 15150
        Bill Amount      : INR 7,450.00
        """
        res = parse_bill_text(sample_text)
        self.assertEqual(res["units_kwh"], 950.0)
        self.assertEqual(res["amount_inr"], 7450.0)
        self.assertEqual(res["confidence"], "medium")
        self.assertTrue(len(res["warnings"]) > 0)

    def test_extract_bill_data_missing_pytesseract_graceful(self) -> None:
        with mock.patch.dict(sys.modules, {"pytesseract": None}):
            res = extract_bill_data(b"not-an-image")
        self.assertIsNone(res["units_kwh"])
        self.assertIsNone(res["amount_inr"])
        self.assertIsNotNone(res["error"])

    def test_extract_bill_data_tesseract_not_found_graceful(self) -> None:
        class FakeTesseractNotFoundError(Exception):
            pass

        fake_pytesseract = types.ModuleType("pytesseract")
        fake_pytesseract.TesseractNotFoundError = FakeTesseractNotFoundError
        fake_pytesseract.pytesseract = types.SimpleNamespace(tesseract_cmd="tesseract")
        fake_pytesseract.image_to_string = mock.MagicMock(
            side_effect=FakeTesseractNotFoundError("tesseract not found")
        )

        with (
            mock.patch.dict(sys.modules, {"pytesseract": fake_pytesseract}),
            mock.patch("ai.ocr._load_pil_image", return_value="fake-img"),
        ):
            res = extract_bill_data(b"fake-bytes", tesseract_cmd="/custom/tesseract")
        self.assertIsNone(res["units_kwh"])
        self.assertIsNone(res["amount_inr"])
        self.assertIn("Tesseract OCR binary was not found", res["error"])


if __name__ == "__main__":
    unittest.main()
