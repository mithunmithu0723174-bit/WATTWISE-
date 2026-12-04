export type Lang = 'en' | 'kn';
export type Theme = 'light' | 'dark';

export interface ApplianceItem {
  id?: number;
  name: string;
  watts: number;
  qty: number;
  hours_per_day: number;
  peak_hours: number;
  after_hours: number;
  category: string;
}

export interface DistrictMeta {
  district: string;
  escom: string;
  escom_name: string;
  website: string;
  lat: number;
  lon: number;
  apr_fy25_trueup_paise_per_kwh: number;
  apr_trueup_status: string;
  apr_trueup_source_url: string;
}

export interface PresetShop {
  id: string;
  title: string;
  shop_name: string;
  business_type: string;
  district: string;
  escom: string;
  sanctioned_load_kw: number;
  billing_month: string;
  actual_kwh: number;
  actual_bill_rs: number;
  roof_area_sqft: number;
  operating_days: number;
  open_hours: number;
  appliances: ApplianceItem[];
}

export interface BillLineItem {
  key: string;
  label: string;
  rate_display: string;
  amount_rs: number;
  formula: string;
  verification_status: 'verified' | 'unverified' | 'user_entered' | string;
  source_url: string;
  effective_date: string;
  last_checked_date: string;
}

export interface KarnatakaBillResult {
  escom: string;
  escom_name: string;
  district: string;
  category: string;
  financial_year: string;
  billing_month: string;
  sanctioned_load_kw: number;
  billed_load_kw: number;
  units_kwh: number;
  energy_rate_rs_per_kwh: number;
  fixed_rate_rs_per_kw: number;
  fppca_rate_rs_per_kwh: number;
  fppca_status: string;
  pg_surcharge_rate_rs_per_kwh: number;
  electricity_tax_pct: number;
  tax_base: string;
  energy_charge_rs: number;
  fixed_charge_rs: number;
  fppca_charge_rs: number;
  pg_surcharge_rs: number;
  electricity_tax_rs: number;
  other_adjustments_rs: number;
  total_exact_rs: number;
  total_bill_rs: number;
  effective_avg_rate_rs_per_kwh: number;
  tod_applicable: boolean;
  gruha_jyothi_eligible: boolean;
  pm_surya_ghar_eligible: boolean;
  line_items: BillLineItem[];
  unverified_items: string[];
  formula: string;
}

export interface WasteFinding {
  appliance: string;
  category: string;
  issue: string;
  severity: 'High' | 'Medium' | 'Low' | string;
  kwh_wasted: number;
  rupees_per_month: number;
  fix: string;
  formula: string;
}

export interface SolarCaseSummary {
  label: string;
  system_kwp: number;
  battery_kwh: number;
  upfront_cost_inr: number;
  annual_bill_inr: number;
  annual_savings_inr: number;
  total_25yr_savings_inr: number;
  payback_years: number | null;
  roi_25yr_pct: number | null;
  co2_avoided_kg_yr: number;
  formula: string;
}

export interface AuditResponse {
  karnataka_bill: KarnatakaBillResult;
  reproduction_check: {
    actual_bill_rs: number;
    calculated_bill_rs: number;
    diff_rs: number;
    diff_pct: number;
    within_tolerance: boolean;
    formula: string;
  } | null;
  tariff_spec: Record<string, unknown>;
  consumption: {
    estimated_kwh: number;
    actual_kwh: number;
    scaling_factor: number;
    gap_kwh: number;
    gap_pct: number;
    connected_load_kw: number;
    formula: string;
    appliances: Array<ApplianceItem & { kwh_month: number; cost_month: number }>;
    categories: Array<{ category: string; kwh: number; cost_inr: number }>;
  };
  waste: {
    items: WasteFinding[];
    total_waste_kwh: number;
    total_waste_rs: number;
    annual_waste_rs: number;
    tod_note: string;
  };
  solar: {
    yield_info: { yield_kwh_per_kwp_day: number; source: string };
    sizing: {
      recommended_kwp: number;
      roof_cap_kwp: number;
      load_cap_kwp: number;
      limiting_factor: string;
      estimated_monthly_generation_kwh: number;
      estimated_panels_count: number;
      formula: string;
    };
    evaluation: {
      cases: {
        no_solar: SolarCaseSummary;
        solar_only: SolarCaseSummary;
        solar_plus_battery: SolarCaseSummary;
      };
      recommended_case: string;
    };
    payback_curve: {
      years: number[];
      series: Record<string, number[]>;
      payback_years: Record<string, number | null>;
    };
    dspv_rules: {
      regulations_title: string;
      export_tariff_dcr_inr_per_kwh: number;
      export_tariff_non_dcr_inr_per_kwh: number;
      max_kwp_rule: string;
      pm_surya_ghar_commercial_eligible: boolean;
      source_url: string;
    };
  };
  energy_flow: {
    grid_kwh: number;
    bill_rs: number;
    calculated_bill_rs: number;
    escom: string;
    productive_kwh: number;
    waste_kwh: number;
    waste_rs: number;
    solar_offset_kwh: number;
    categories: Array<{ category: string; kwh: number; cost_inr: number }>;
  };
  audit_result: {
    shop_name: string;
    monthly_bill_inr: number;
    monthly_kwh: number;
    waste_kwh: number;
    waste_cost_inr: number;
    total_savings_inr_per_month: number;
    actions: Array<{
      rank: number;
      title: string;
      action: string;
      headline: string;
      savings_inr_per_month: number;
      annual_savings_inr: number;
      savings_kwh_per_month: number;
      cost_inr: number | null;
      payback_months: number | null;
      category: string;
      why: string;
      formula: string;
    }>;
    solar: Record<string, unknown>;
  };
}

export interface ShopSetupState {
  shop_id: number | null;
  shop_name: string;
  business_type: string;
  district: string;
  sanctioned_load_kw: number;
  billing_month: string;
  actual_kwh: number;
  actual_bill_rs: number;
  operating_days: number;
  open_hours: number;
  roof_area_sqft: number;
  fppca_rs_per_kwh: number | null;
  other_adjustments_rs: number;
  demand_based_optional: boolean;
  rural_panchayat_rebate: boolean;
  tax_base: 'energy_and_fixed' | 'all_current_charges' | 'energy_only';
  appliances: ApplianceItem[];
}

export interface AuthUser {
  id: number;
  email: string;
  role: 'shop_owner' | 'admin' | string;
  preferred_lang: Lang;
  is_active: boolean;
}

export interface StoredBill {
  id: number;
  shop_id: number;
  billing_month: string;
  units_kwh: number;
  total_bill_inr: number;
  energy_charge_inr: number;
  fixed_charge_inr: number;
  fppca_inr: number;
  pg_surcharge_inr: number;
  tax_inr: number;
  other_adjustments_inr: number;
  source: string;
  ocr_confirmed: boolean;
  consent_recorded_at: string | null;
}

export interface ForecastResult {
  status: 'insufficient_data' | 'ready' | string;
  bill_count: number;
  minimum_required: number;
  next_month_units_kwh: number | null;
  next_month_bill_inr: number | null;
  latest_month?: string | null;
  latest_units_kwh?: number | null;
  prior_baseline_units_kwh?: number | null;
  anomaly_detected: boolean;
  anomaly_pct: number | null;
  anomaly_direction?: string | null;
  z_score?: number | null;
  rate_anomaly_detected?: boolean;
  rate_pct_diff?: number | null;
  message: string;
  formula: string;
}

export interface ChatQuota {
  usage_date: string;
  used: number;
  limit: number;
  remaining: number;
  tokens_used: number;
  token_limit: number;
}

export interface ChatToolCall {
  tool: string;
  formula: string;
}

export interface ChatMessageItem {
  id?: number;
  role: 'user' | 'assistant' | string;
  lang: Lang | string;
  content: string;
  tool_calls?: ChatToolCall[];
}
