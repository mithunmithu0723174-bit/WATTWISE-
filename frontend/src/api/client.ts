import type {
  ApplianceItem,
  AuditResponse,
  AuthUser,
  DistrictMeta,
  ForecastResult,
  PresetShop,
  ShopSetupState,
  StoredBill,
} from '../types/wattwise';

const TOKEN_KEY = 'wattwise_access_token';
let csrfMemory: string | null = null;

export function getStoredToken(): string | null {
  return null;
}

export function setStoredToken(token: string | null): void {
  // Sessions are stored strictly in HttpOnly cookies; wipe any legacy token
  try {
    localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore
  }
  if (!token) csrfMemory = null;
}

function readCookie(name: string): string | null {
  try {
    const match = document.cookie
      .split(';')
      .map((c) => c.trim())
      .find((c) => c.startsWith(`${name}=`));
    return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
  } catch {
    return null;
  }
}

export function setCsrfToken(token: string | null): void {
  csrfMemory = token;
}

async function ensureCsrfToken(): Promise<string | null> {
  const fromCookie = readCookie('ww_csrf');
  if (fromCookie) {
    csrfMemory = fromCookie;
    return fromCookie;
  }
  if (csrfMemory) return csrfMemory;
  try {
    const res = await fetch('/api/auth/csrf', { credentials: 'include' });
    if (res.ok) {
      const data = (await res.json()) as { csrf_token?: string };
      if (data.csrf_token) {
        csrfMemory = data.csrf_token;
        return csrfMemory;
      }
    }
  } catch {
    // ignore
  }
  return null;
}

async function requestJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method ?? 'GET').toUpperCase();
  const headers = new Headers(init.headers);
  if (!(init.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (!['GET', 'HEAD', 'OPTIONS'].includes(method) && !headers.has('X-CSRF-Token')) {
    const csrf = await ensureCsrfToken();
    if (csrf) headers.set('X-CSRF-Token', csrf);
  }

  const res = await fetch(path, {
    ...init,
    headers,
    credentials: 'include',
  });
  const text = await res.text();
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!res.ok) {
    const detail =
      data && typeof data === 'object' && 'detail' in data
        ? String((data as { detail: unknown }).detail)
        : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data as T;
}

export const api = {
  getPresets: () => requestJson<{ presets: PresetShop[] }>('/api/presets'),
  getDistricts: () => requestJson<{ count: number; districts: DistrictMeta[] }>('/api/tariffs/districts'),
  getKarnatakaTariffs: () => requestJson<{ catalog: Record<string, unknown>; db_schedules: unknown[]; db_fppca: unknown[] }>('/api/tariffs/karnataka'),
  runAudit: (payload: ShopSetupState) =>
    requestJson<AuditResponse>('/api/calc/audit', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  compareSchedule: (payload: {
    before_appliances: ApplianceItem[];
    after_appliances: ApplianceItem[];
    district: string;
    sanctioned_load_kw: number;
    billing_month: string;
    operating_days: number;
  }) =>
    requestJson<{
      escom: string;
      before_kwh: number;
      after_kwh: number;
      before_cost_inr: number;
      after_cost_inr: number;
      kwh_saved: number;
      rupees_saved: number;
      annual_rupees_saved: number;
      savings_pct: number;
      formula: string;
    }>('/api/calc/schedule-compare', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  evaluateSolar: (payload: {
    district: string;
    monthly_kwh: number;
    roof_area_sqft: number;
    sanctioned_load_kw: number;
    billing_month: string;
    actual_bill_rs?: number;
    system_kwp?: number;
    battery_kwh?: number;
  }) =>
    requestJson<{
      escom: string;
      district: string;
      sanctioned_load_kw: number;
      max_allowed_kwp: number;
      yield_info: { yield_kwh_per_kwp_day: number; source: string };
      sizing: AuditResponse['solar']['sizing'];
      evaluation: AuditResponse['solar']['evaluation'];
      payback_curve: AuditResponse['solar']['payback_curve'];
      dspv_rules: AuditResponse['solar']['dspv_rules'];
    }>('/api/calc/solar-evaluate', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  explainAudit: (audit_result: AuditResponse['audit_result']) =>
    requestJson<{ text: string; source: string; model: string | null; fallback_reason: string | null }>('/api/ai/explain', {
      method: 'POST',
      body: JSON.stringify({ audit_result }),
    }),
  me: () =>
    requestJson<{
      authenticated: boolean;
      user: AuthUser | null;
      shops: Array<{ id: number; name: string; district: string; escom: string; sanctioned_load_kw: number }>;
    }>('/api/auth/me'),
  register: async (payload: { email: string; password: string; preferred_lang: 'en' | 'kn'; shop_name: string; district: string }) => {
    const data = await requestJson<{ user: AuthUser; default_shop_id: number; access_token: string; csrf_token?: string }>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (data.csrf_token) setCsrfToken(data.csrf_token);
    return data;
  },
  login: async (payload: { email: string; password: string }) => {
    const data = await requestJson<{ user: AuthUser; default_shop_id: number | null; access_token: string; csrf_token?: string }>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
    if (data.csrf_token) setCsrfToken(data.csrf_token);
    return data;
  },
  logout: () => requestJson<{ logged_out: boolean }>('/api/auth/logout', { method: 'POST' }),
  deleteMyData: () => requestJson<{ deleted: boolean }>('/api/users/me/data', { method: 'DELETE' }),
  getShop: (shopId: number) => requestJson<{ shop: Record<string, unknown> }>(`/api/shops/${shopId}`),
  updateShop: (shopId: number, payload: Record<string, unknown>) =>
    requestJson<{ shop: Record<string, unknown> }>(`/api/shops/${shopId}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  saveShopAppliances: (shopId: number, appliances: ApplianceItem[]) =>
    requestJson<{ shop: Record<string, unknown> }>(`/api/shops/${shopId}/appliances`, {
      method: 'PUT',
      body: JSON.stringify(appliances),
    }),
  ocrBill: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return requestJson<{
      units_kwh: number | null;
      amount_inr: number | null;
      billing_month?: string | null;
      sanctioned_load_kw?: number | null;
      confidence: string;
      warnings: string[];
      error: string | null;
      requires_confirmation: boolean;
    }>('/api/bills/ocr', { method: 'POST', body: fd });
  },
  listBills: (shopId: number) => requestJson<{ bills: StoredBill[] }>(`/api/shops/${shopId}/bills`),
  createBill: (
    shopId: number,
    payload: {
      billing_month: string;
      units_kwh: number;
      total_bill_inr: number;
      fppca_rs_per_kwh?: number | null;
      other_adjustments_rs?: number;
      source?: 'manual' | 'ocr';
      ocr_confirmed?: boolean;
      consent: boolean;
    },
  ) =>
    requestJson<{ bill: StoredBill }>(`/api/shops/${shopId}/bills`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteBill: (shopId: number, billId: number) =>
    requestJson<{ deleted: boolean }>(`/api/shops/${shopId}/bills/${billId}`, { method: 'DELETE' }),
  getForecast: (shopId: number) => requestJson<ForecastResult>(`/api/shops/${shopId}/forecast`),
  getAdminOverview: () =>
    requestJson<{
      users: AuthUser[];
      tariffs: Array<Record<string, unknown>>;
      fppca: Array<Record<string, unknown>>;
      audit_logs: Array<{ id: number; actor_user_id: number | null; action: string; target_type: string; target_id: string; created_at: string | null }>;
    }>('/api/admin/overview'),
  upsertFppca: (payload: Record<string, unknown>) =>
    requestJson<{ fppca: Record<string, unknown> }>('/api/admin/fppca', { method: 'PUT', body: JSON.stringify(payload) }),
  toggleUserActive: (userId: number, isActive: boolean) =>
    requestJson<{ user_id: number; is_active: boolean }>(`/api/admin/users/${userId}?is_active=${isActive}`, {
      method: 'PATCH',
    }),
  getShopChat: (shopId: number) =>
    requestJson<{
      shop_id: number;
      ai_key_configured: boolean;
      quota: { usage_date: string; used: number; limit: number; remaining: number; tokens_used: number; token_limit: number };
      messages: Array<{ id: number; role: string; lang: string; content: string; tool_calls: Array<{ tool: string; formula: string }> }>;
    }>(`/api/shops/${shopId}/chat`),
  sendShopChat: (shopId: number, payload: { message: string; lang: 'en' | 'kn'; untrusted_bill_text?: string | null }) =>
    requestJson<{
      reply: string;
      lang: string;
      status: string;
      model: string | null;
      tool_calls: Array<{ tool: string; formula: string }>;
      formulas: string[];
      quota: { usage_date: string; used: number; limit: number; remaining: number; tokens_used: number; token_limit: number };
    }>(`/api/shops/${shopId}/chat`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  clearShopChat: (shopId: number) =>
    requestJson<{ cleared: boolean }>(`/api/shops/${shopId}/chat`, { method: 'DELETE' }),
};
