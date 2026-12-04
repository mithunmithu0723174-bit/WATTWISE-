import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';

const MOCK_AUDIT = {
  karnataka_bill: {
    escom: 'BESCOM',
    escom_name: 'Bangalore Electricity Supply Company Limited',
    district: 'Bengaluru Urban',
    category: 'LT-3(a)',
    financial_year: 'FY2026-27',
    billing_month: '2026-11',
    sanctioned_load_kw: 5.0,
    billed_load_kw: 5.0,
    units_kwh: 1559.0,
    energy_rate_rs_per_kwh: 6.8,
    fixed_rate_rs_per_kw: 215.0,
    fppca_rate_rs_per_kwh: 0.0,
    fppca_status: 'unverified',
    pg_surcharge_rate_rs_per_kwh: 0.35,
    electricity_tax_pct: 9.0,
    tax_base: 'energy_and_fixed',
    energy_charge_rs: 10601.2,
    fixed_charge_rs: 1075.0,
    fppca_charge_rs: 0.0,
    pg_surcharge_rs: 545.65,
    electricity_tax_rs: 1050.86,
    other_adjustments_rs: 0.0,
    total_exact_rs: 13272.71,
    total_bill_rs: 13273.0,
    effective_avg_rate_rs_per_kwh: 8.51,
    tod_applicable: false,
    gruha_jyothi_eligible: false,
    pm_surya_ghar_eligible: false,
    line_items: [
      {
        key: 'energy_charge',
        label: 'Energy Charge (LT-3a)',
        rate_display: '₹6.80/kWh × 1559.0 kWh',
        amount_rs: 10601.2,
        formula: '1559.00 kWh × ₹6.80/kWh = ₹10601.20',
        verification_status: 'verified',
        source_url: 'https://bescom.karnataka.gov.in/',
        effective_date: '2026-04-01',
        last_checked_date: '2026-12-04',
      },
    ],
    unverified_items: ['FPPCA (BESCOM, 2026-11)'],
    formula: 'Energy + Fixed + FPPCA + P&G + Tax',
  },
  reproduction_check: {
    actual_bill_rs: 13273.0,
    calculated_bill_rs: 13273.0,
    diff_rs: 0.0,
    diff_pct: 0.0,
    within_tolerance: true,
    formula: '0.00%',
  },
  tariff_spec: { type: 'flat' },
  consumption: {
    estimated_kwh: 1559.0,
    actual_kwh: 1559.0,
    scaling_factor: 1.0,
    gap_kwh: 0.0,
    gap_pct: 0.0,
    connected_load_kw: 3.97,
    formula: 'sum = 1559 kWh',
    appliances: [
      { name: 'LED Sign Board (Main)', watts: 180, qty: 1, hours_per_day: 12, peak_hours: 4, after_hours: 6, category: 'Signage', kwh_month: 64.8, cost_month: 500 },
    ],
    categories: [{ category: 'Signage', kwh: 64.8, cost_inr: 500 }],
  },
  waste: {
    items: [
      {
        appliance: 'LED Sign Board (Main)',
        category: 'Signage',
        issue: 'After-hours usage',
        severity: 'Medium',
        kwh_wasted: 32.4,
        rupees_per_month: 250.0,
        fix: 'Install timer switch for signage',
        formula: '64.8 * 6/12 = 32.4 kWh',
      },
    ],
    total_waste_kwh: 32.4,
    total_waste_rs: 250.0,
    annual_waste_rs: 3000.0,
    tod_note: 'No ToD on Karnataka LT-3(a).',
  },
  solar: {
    yield_info: { yield_kwh_per_kwp_day: 4.16, source: 'pvgis' },
    sizing: {
      recommended_kwp: 3.19,
      roof_cap_kwp: 3.19,
      load_cap_kwp: 5.0,
      limiting_factor: 'roof',
      estimated_monthly_generation_kwh: 398.0,
      estimated_panels_count: 6,
      formula: 'min(roof, load)',
    },
    evaluation: {
      recommended_case: 'solar_only',
      cases: {
        no_solar: { label: 'No Solar', system_kwp: 0, battery_kwh: 0, upfront_cost_inr: 0, annual_bill_inr: 159276, annual_savings_inr: 0, total_25yr_savings_inr: 0, payback_years: null, roi_25yr_pct: null, co2_avoided_kg_yr: 0, formula: '' },
        solar_only: { label: 'Solar Only', system_kwp: 3.19, battery_kwh: 0, upfront_cost_inr: 175450, annual_bill_inr: 118032, annual_savings_inr: 41244, total_25yr_savings_inr: 443210, payback_years: 4.3, roi_25yr_pct: 252, co2_avoided_kg_yr: 3900, formula: '' },
        solar_plus_battery: { label: 'Solar + Battery', system_kwp: 3.19, battery_kwh: 6, upfront_cost_inr: 265450, annual_bill_inr: 118032, annual_savings_inr: 41244, total_25yr_savings_inr: 353210, payback_years: 6.5, roi_25yr_pct: 133, co2_avoided_kg_yr: 3900, formula: '' },
      },
    },
    payback_curve: {
      years: [0, 1, 2, 3, 4, 5],
      series: { solar_only: [-175450, -134206, -92962, -51718, -10474, 30770], solar_plus_battery: [-265450, -224206, -182962, -141718, -100474, -59230] },
      payback_years: { solar_only: 4.3, solar_plus_battery: 6.5 },
    },
    dspv_rules: {
      regulations_title: 'KERC DSPV Regulations 2026',
      export_tariff_dcr_inr_per_kwh: 3.11,
      export_tariff_non_dcr_inr_per_kwh: 2.34,
      max_kwp_rule: 'up to sanctioned load',
      pm_surya_ghar_commercial_eligible: false,
      source_url: 'https://kerc.karnataka.gov.in/',
    },
  },
  energy_flow: {
    grid_kwh: 1559,
    bill_rs: 13273,
    calculated_bill_rs: 13273,
    escom: 'BESCOM',
    productive_kwh: 1526.6,
    waste_kwh: 32.4,
    waste_rs: 250,
    solar_offset_kwh: 398,
    categories: [{ category: 'Signage', kwh: 64.8, cost_inr: 500 }],
  },
  audit_result: {
    shop_name: 'Sri Lakshmi Kirana',
    monthly_bill_inr: 13273,
    monthly_kwh: 1559,
    waste_kwh: 32.4,
    waste_cost_inr: 250,
    total_savings_inr_per_month: 3687,
    actions: [],
    solar: {},
  },
};

describe('WattWise Phase 2 React App', () => {
  beforeEach(() => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (url: RequestInfo | URL) => {
        const s = String(url);
        let body: unknown = {};
        if (s.includes('/api/presets')) {
          body = { presets: [] };
        } else if (s.includes('/api/tariffs/districts')) {
          body = { count: 1, districts: [{ district: 'Bengaluru Urban', escom: 'BESCOM', escom_name: 'BESCOM', website: '', lat: 12.97, lon: 77.59, apr_fy25_trueup_paise_per_kwh: 56, apr_trueup_status: 'verified', apr_trueup_source_url: '' }] };
        } else if (s.includes('/api/auth/me')) {
          body = { authenticated: false, user: null, shops: [] };
        } else if (s.includes('/api/calc/audit')) {
          body = MOCK_AUDIT;
        }
        return new Response(JSON.stringify(body), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }),
    );
  });

  it('supports EN/Kannada, light/dark mode, reduced motion, and dashboard navigation', async () => {
    window.history.pushState({}, '', '/');
    render(<App />);

    expect(screen.getByText(/See where every rupee/i)).toBeInTheDocument();

    // Toggle English <-> Kannada
    fireEvent.click(screen.getByLabelText(/Toggle language/i));
    expect(screen.getByText(/ನಿಮ್ಮ ಅಂಗಡಿಯ ವಿದ್ಯುತ್ ಬಿಲ್/i)).toBeInTheDocument();
    fireEvent.click(screen.getByLabelText(/Toggle language/i));

    // Toggle light <-> dark mode
    fireEvent.click(screen.getByLabelText(/Toggle light and dark theme/i));
    expect(document.documentElement.classList.contains('dark')).toBe(true);

    // Toggle reduced motion
    fireEvent.click(screen.getByLabelText(/Toggle animations/i));

    // Navigate to Dashboard and inspect calc-backed energy flow + unverified badge
    fireEvent.click(screen.getByText(/Try Kirana Demo Now/i));
    await waitFor(() => expect(screen.getByTestId('energy-flow-diagram')).toBeInTheDocument());
    expect(screen.getByText(/Energy Charge \(LT-3a\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/UNVERIFIED/i).length).toBeGreaterThan(0);
  });
});
