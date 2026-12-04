import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Camera, Plus, Save, Trash2, UploadCloud } from 'lucide-react';
import { api } from '../api/client';
import { PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { useTranslator } from '../i18n/translations';
import type { ApplianceItem } from '../types/wattwise';

const CATEGORIES = ['Refrigeration', 'Cooling', 'Lighting', 'Signage', 'Heating', 'IT & Billing', 'Equipment', 'Other'];
const MONTH_OPTIONS = ['2026-12', '2026-11', '2026-10', '2026-09', '2026-08', '2026-07', '2026-06', '2026-05', '2026-04', '2026-03', '2026-02', '2026-01'];

export const ShopSetupPage: React.FC = () => {
  const navigate = useNavigate();
  const { lang, shop, setShop, presets, districts, loadPreset, runAudit, loadingAudit, user } = useApp();
  const t = useTranslator(lang);

  const [ocrStatus, setOcrStatus] = useState<string | null>(null);
  const [ocrDetected, setOcrDetected] = useState<{
    units_kwh: number | null;
    amount_inr: number | null;
    billing_month: string | null;
    sanctioned_load_kw: number | null;
  } | null>(null);
  const [saveMsg, setSaveMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const selectedDistrictMeta = districts.find((d) => d.district === shop.district);
  const assignedEscom = selectedDistrictMeta?.escom ?? 'BESCOM';

  const handleOcrFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setOcrStatus('Reading bill photo...');
    setOcrDetected(null);
    try {
      const res = await api.ocrBill(file);
      if (res.error) {
        setOcrStatus(res.error);
      } else {
        setOcrDetected({
          units_kwh: res.units_kwh,
          amount_inr: res.amount_inr,
          billing_month: res.billing_month ?? null,
          sanctioned_load_kw: res.sanctioned_load_kw ?? null,
        });
        setOcrStatus(`OCR confidence: ${res.confidence}. Please verify and confirm fields before applying.`);
      }
    } catch (err) {
      setOcrStatus(err instanceof Error ? err.message : 'OCR failed.');
    }
  };

  const applyOcrValues = () => {
    if (!ocrDetected) return;
    setShop((prev) => ({
      ...prev,
      actual_kwh: ocrDetected.units_kwh ?? prev.actual_kwh,
      actual_bill_rs: ocrDetected.amount_inr ?? prev.actual_bill_rs,
      billing_month: ocrDetected.billing_month ?? prev.billing_month,
      sanctioned_load_kw: ocrDetected.sanctioned_load_kw ?? prev.sanctioned_load_kw,
    }));
    setOcrStatus('Confirmed OCR values copied into form.');
  };

  const updateAppliance = (idx: number, patch: Partial<ApplianceItem>) => {
    setShop((prev) => {
      const next = [...prev.appliances];
      const merged = { ...next[idx], ...patch };
      if (merged.after_hours > merged.hours_per_day) merged.after_hours = merged.hours_per_day;
      next[idx] = merged;
      return { ...prev, appliances: next };
    });
  };

  const addAppliance = () => {
    setShop((prev) => ({
      ...prev,
      appliances: [
        ...prev.appliances,
        { name: 'LED Tube Light', watts: 20, qty: 2, hours_per_day: 12, peak_hours: 3, after_hours: 0, category: 'Lighting' },
      ],
    }));
  };

  const removeAppliance = (idx: number) => {
    setShop((prev) => ({ ...prev, appliances: prev.appliances.filter((_, i) => i !== idx) }));
  };

  const handleRunAndSave = async () => {
    setErrorMsg(null);
    setSaveMsg(null);
    if (user && shop.shop_id) {
      try {
        await api.updateShop(shop.shop_id, {
          name: shop.shop_name,
          business_type: shop.business_type,
          district: shop.district,
          sanctioned_load_kw: shop.sanctioned_load_kw,
          open_hours_per_day: shop.open_hours,
          operating_days: shop.operating_days,
          roof_area_m2: Number((shop.roof_area_sqft * 0.092903).toFixed(2)),
        });
        await api.saveShopAppliances(shop.shop_id, shop.appliances);
      } catch (err) {
        setErrorMsg(err instanceof Error ? err.message : 'Could not save to shop profile.');
      }
    }
    const res = await runAudit();
    if (res) {
      setSaveMsg('Audit updated in calc/!');
      navigate('/dashboard');
    }
  };

  return (
    <PageTransition className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold">{t('navSetup')}</h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
            Choose a sample shop or enter your Karnataka LT-3(a) shop bill and appliances.
          </p>
        </div>

        <div className="flex flex-wrap gap-2">
          {presets.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => loadPreset(p.id)}
              className="rounded-xl border border-slate-200 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-1.5 text-xs font-semibold hover:border-teal-500"
            >
              {p.title}
            </button>
          ))}
        </div>
      </div>

      {/* Optional Bill Photo OCR */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Camera className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            <span>Optional: Read Units &amp; Amount from Bill Photo (Unpersisted Preview)</span>
          </div>
          <label className="inline-flex items-center gap-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 px-3 py-1.5 text-xs font-semibold cursor-pointer hover:bg-slate-200 dark:hover:bg-slate-700">
            <UploadCloud className="w-3.5 h-3.5" />
            <span>Upload Bill</span>
            <input type="file" accept="image/png,image/jpeg,image/webp" onChange={handleOcrFile} className="hidden" />
          </label>
        </div>
        {ocrStatus && <p className="text-xs text-slate-600 dark:text-slate-300">{ocrStatus}</p>}
        {ocrDetected && (
          <div className="rounded-xl bg-amber-50 dark:bg-amber-950/30 border border-amber-200 dark:border-amber-800 p-3 text-xs space-y-2">
            <div className="font-semibold text-amber-900 dark:text-amber-200">
              Confirm Extracted Bill Fields before applying:
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
              <label className="flex flex-col">
                <span className="text-[10px]">Units (kWh)</span>
                <input
                  type="number"
                  value={ocrDetected.units_kwh ?? ''}
                  onChange={(e) =>
                    setOcrDetected((prev) =>
                      prev ? { ...prev, units_kwh: e.target.value === '' ? null : Number(e.target.value) } : prev,
                    )
                  }
                  className="rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 px-2 py-1"
                />
              </label>
              <label className="flex flex-col">
                <span className="text-[10px]">Bill (₹)</span>
                <input
                  type="number"
                  value={ocrDetected.amount_inr ?? ''}
                  onChange={(e) =>
                    setOcrDetected((prev) =>
                      prev ? { ...prev, amount_inr: e.target.value === '' ? null : Number(e.target.value) } : prev,
                    )
                  }
                  className="rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 px-2 py-1"
                />
              </label>
              <label className="flex flex-col">
                <span className="text-[10px]">Month (YYYY-MM)</span>
                <input
                  type="text"
                  value={ocrDetected.billing_month ?? ''}
                  placeholder="2026-11"
                  onChange={(e) =>
                    setOcrDetected((prev) => (prev ? { ...prev, billing_month: e.target.value || null } : prev))
                  }
                  className="rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 px-2 py-1"
                />
              </label>
              <label className="flex flex-col">
                <span className="text-[10px]">Load (kW)</span>
                <input
                  type="number"
                  step={0.5}
                  value={ocrDetected.sanctioned_load_kw ?? ''}
                  onChange={(e) =>
                    setOcrDetected((prev) =>
                      prev ? { ...prev, sanctioned_load_kw: e.target.value === '' ? null : Number(e.target.value) } : prev,
                    )
                  }
                  className="rounded-lg border border-amber-300 dark:border-amber-700 bg-white dark:bg-slate-900 px-2 py-1"
                />
              </label>
            </div>
            <button
              type="button"
              onClick={applyOcrValues}
              className="rounded-lg bg-amber-500 text-slate-950 font-semibold px-3 py-1.5"
            >
              Confirm &amp; Apply Extracted Fields
            </button>
          </div>
        )}
      </section>

      {/* Shop & Karnataka Tariff Controls */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
        <div>
          <label className="block text-xs font-medium mb-1">Shop Name</label>
          <input
            type="text"
            value={shop.shop_name}
            onChange={(e) => setShop((p) => ({ ...p, shop_name: e.target.value }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Karnataka District (Auto-ESCOM)</label>
          <select
            aria-label="Karnataka District"
            value={shop.district}
            onChange={(e) => setShop((p) => ({ ...p, district: e.target.value }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
          >
            {(districts.length > 0 ? districts : [{ district: 'Bengaluru Urban', escom: 'BESCOM' }]).map((d) => (
              <option key={d.district} value={d.district}>
                {d.district} — {d.escom}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Assigned ESCOM &amp; Category</label>
          <input
            type="text"
            readOnly
            value={`${assignedEscom} · LT-3(a) Commercial (No ToD)`}
            className="w-full rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-100 dark:bg-slate-800 px-3 py-2 text-sm font-semibold text-teal-700 dark:text-teal-300"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Sanctioned Load (kW)</label>
          <input
            type="number"
            min={0.5}
            max={149}
            step={0.5}
            value={shop.sanctioned_load_kw}
            onChange={(e) => setShop((p) => ({ ...p, sanctioned_load_kw: Number(e.target.value) || 1 }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Billing Month</label>
          <select
            value={shop.billing_month}
            onChange={(e) => setShop((p) => ({ ...p, billing_month: e.target.value }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
          >
            {MONTH_OPTIONS.map((m) => (
              <option key={m} value={m}>
                {m}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Monthly Units Billed (kWh)</label>
          <input
            type="number"
            min={0}
            value={shop.actual_kwh}
            onChange={(e) => setShop((p) => ({ ...p, actual_kwh: Number(e.target.value) || 0 }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Monthly Bill Paid (₹)</label>
          <input
            type="number"
            min={0}
            value={shop.actual_bill_rs}
            onChange={(e) => setShop((p) => ({ ...p, actual_bill_rs: Number(e.target.value) || 0 }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Shop Open Hours / Day</label>
          <input
            type="number"
            min={1}
            max={24}
            step={0.5}
            value={shop.open_hours}
            onChange={(e) => setShop((p) => ({ ...p, open_hours: Number(e.target.value) || 12 }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Roof Area (sq.ft)</label>
          <input
            type="number"
            min={0}
            value={shop.roof_area_sqft}
            onChange={(e) => setShop((p) => ({ ...p, roof_area_sqft: Number(e.target.value) || 0 }))}
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>

        <div>
          <label className="block text-xs font-medium mb-1">Paper Bill FPPCA Override (₹/kWh, optional)</label>
          <input
            type="number"
            step={0.01}
            placeholder="Leave empty if unverified"
            value={shop.fppca_rs_per_kwh ?? ''}
            onChange={(e) =>
              setShop((p) => ({
                ...p,
                fppca_rs_per_kwh: e.target.value === '' ? null : Number(e.target.value),
              }))
            }
            className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
          />
        </div>
      </section>

      {/* Appliances Editor */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-sm sm:text-base font-bold">Shop Appliances ({shop.appliances.length})</h2>
          <button
            type="button"
            onClick={addAppliance}
            className="inline-flex items-center gap-1 rounded-xl bg-teal-600 text-white px-3 py-1.5 text-xs font-semibold hover:bg-teal-700"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Add Appliance</span>
          </button>
        </div>

        <div className="space-y-2.5">
          {shop.appliances.map((item, idx) => (
            <div
              key={`${item.name}-${idx}`}
              className="grid grid-cols-2 sm:grid-cols-12 gap-2 items-center rounded-xl border border-slate-200 dark:border-slate-800 p-2.5 text-xs"
            >
              <input
                type="text"
                aria-label="Appliance name"
                value={item.name}
                onChange={(e) => updateAppliance(idx, { name: e.target.value })}
                className="col-span-2 sm:col-span-4 rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1.5"
              />
              <select
                value={item.category}
                onChange={(e) => updateAppliance(idx, { category: e.target.value })}
                className="col-span-1 sm:col-span-2 rounded-lg border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-2 py-1.5"
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>
                    {c}
                  </option>
                ))}
              </select>
              <label className="sm:col-span-1 flex flex-col">
                <span className="text-[10px] text-slate-400">Watts</span>
                <input
                  type="number"
                  min={0}
                  value={item.watts}
                  onChange={(e) => updateAppliance(idx, { watts: Number(e.target.value) || 0 })}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
                />
              </label>
              <label className="sm:col-span-1 flex flex-col">
                <span className="text-[10px] text-slate-400">Qty</span>
                <input
                  type="number"
                  min={0}
                  value={item.qty}
                  onChange={(e) => updateAppliance(idx, { qty: Math.max(0, Math.round(Number(e.target.value) || 0)) })}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
                />
              </label>
              <label className="sm:col-span-1 flex flex-col">
                <span className="text-[10px] text-slate-400">Hrs/day</span>
                <input
                  type="number"
                  min={0}
                  max={24}
                  step={0.5}
                  value={item.hours_per_day}
                  onChange={(e) => updateAppliance(idx, { hours_per_day: Number(e.target.value) || 0 })}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
                />
              </label>
              <label className="sm:col-span-2 flex flex-col">
                <span className="text-[10px] text-slate-400">After-hrs (h/day)</span>
                <input
                  type="number"
                  min={0}
                  max={item.hours_per_day}
                  step={0.5}
                  value={item.after_hours}
                  onChange={(e) => updateAppliance(idx, { after_hours: Number(e.target.value) || 0 })}
                  className="rounded-lg border border-slate-300 dark:border-slate-700 bg-transparent px-2 py-1"
                />
              </label>
              <button
                type="button"
                aria-label="Remove appliance"
                onClick={() => removeAppliance(idx)}
                className="justify-self-end p-1.5 text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-lg"
              >
                <Trash2 className="w-4 h-4" />
              </button>
            </div>
          ))}
        </div>
      </section>

      {errorMsg && (
        <div className="rounded-xl bg-rose-50 dark:bg-rose-950/40 border border-rose-200 dark:border-rose-800 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
          {errorMsg}
        </div>
      )}
      {saveMsg && (
        <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/40 border border-emerald-200 dark:border-emerald-800 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
          {saveMsg}
        </div>
      )}

      <button
        type="button"
        disabled={loadingAudit}
        onClick={handleRunAndSave}
        className="w-full sm:w-auto inline-flex items-center justify-center gap-2 rounded-xl bg-teal-600 text-white font-bold px-6 py-3 text-sm hover:bg-teal-700 disabled:opacity-60"
      >
        <Save className="w-4 h-4" />
        <span>{loadingAudit ? 'Calculating...' : t('runAudit')}</span>
      </button>
    </PageTransition>
  );
};
