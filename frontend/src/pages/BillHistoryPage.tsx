import React, { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Camera, Plus, Receipt, Trash2, TrendingUp } from 'lucide-react';
import { api } from '../api/client';
import { PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';
import type { ForecastResult, StoredBill } from '../types/wattwise';

export const BillHistoryPage: React.FC = () => {
  const { lang, user, shop } = useApp();
  const t = useTranslator(lang);
  const [bills, setBills] = useState<StoredBill[]>([]);
  const [forecast, setForecast] = useState<ForecastResult | null>(null);
  const [month, setMonth] = useState('2026-11');
  const [units, setUnits] = useState(shop.actual_kwh);
  const [amount, setAmount] = useState(shop.actual_bill_rs);
  const [ocrUsed, setOcrUsed] = useState(false);
  const [ocrConfirmed, setOcrConfirmed] = useState(true);
  const [consent, setConsent] = useState(false);
  const [ocrNote, setOcrNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadHistory = async (shopId: number) => {
    try {
      const [bRes, fRes] = await Promise.all([api.listBills(shopId), api.getForecast(shopId)]);
      setBills(bRes.bills);
      setForecast(fRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load bills.');
    }
  };

  useEffect(() => {
    if (user && shop.shop_id) {
      loadHistory(shop.shop_id);
    }
  }, [user, shop.shop_id]);

  const handleOcr = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setError(null);
    setOcrNote('Scanning bill photo...');
    try {
      const res = await api.ocrBill(file);
      if (res.error) {
        setOcrNote(res.error);
      } else {
        if (res.units_kwh !== null) setUnits(res.units_kwh);
        if (res.amount_inr !== null) setAmount(res.amount_inr);
        if (res.billing_month) setMonth(res.billing_month);
        setOcrUsed(true);
        setOcrConfirmed(false);
        setOcrNote(
          `Extracted -> Month: ${res.billing_month ?? month}, Units: ${res.units_kwh ?? 'N/A'} kWh, Amount: ₹${res.amount_inr ?? 'N/A'}. Review values and tick confirmation below before saving.`,
        );
      }
    } catch (err) {
      setOcrNote(err instanceof Error ? err.message : 'OCR error.');
    }
  };

  const handleSaveBill = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!shop.shop_id) return;
    setError(null);
    try {
      await api.createBill(shop.shop_id, {
        billing_month: month,
        units_kwh: units,
        total_bill_inr: amount,
        source: ocrUsed ? 'ocr' : 'manual',
        ocr_confirmed: ocrConfirmed,
        consent,
      });
      setConsent(false);
      setOcrUsed(false);
      setOcrNote('Bill saved with ESCOM LT-3(a) breakdown.');
      await loadHistory(shop.shop_id);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not save bill.');
    }
  };

  const handleDelete = async (billId: number) => {
    if (!shop.shop_id) return;
    await api.deleteBill(shop.shop_id, billId);
    await loadHistory(shop.shop_id);
  };

  if (!user || !shop.shop_id) {
    return (
      <PageTransition className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 text-center space-y-3">
        <Receipt className="w-8 h-8 text-teal-600 mx-auto" />
        <h1 className="text-lg font-bold">{t('navBills')}</h1>
        <p className="text-xs sm:text-sm text-slate-500">
          Sign in or create a shop account to save monthly bills with your explicit consent and view next-month estimates.
        </p>
        <Link to="/auth" className="inline-block rounded-xl bg-teal-600 text-white px-4 py-2 text-xs font-bold">
          {t('signUpCta')}
        </Link>
      </PageTransition>
    );
  }

  return (
    <PageTransition className="space-y-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
          <Receipt className="w-5 h-5 text-teal-600 dark:text-teal-400" />
          <span>{t('navBills')}</span>
        </h1>
        <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
          Needs at least 3 monthly bills before showing next-month estimate &amp; spike alerts.
        </p>
      </div>

      {/* Forecast status card */}
      {forecast && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-2">
          <div className="flex items-center gap-2 text-sm font-bold">
            <TrendingUp className="w-4 h-4 text-teal-600" />
            <span>Next-Month Estimate &amp; Usage Alert</span>
          </div>
          {forecast.status === 'insufficient_data' ? (
            <div className="flex items-start gap-2 text-xs text-amber-700 dark:text-amber-300">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{forecast.message}</span>
            </div>
          ) : (
            <div className="text-xs sm:text-sm space-y-1">
              <div>
                Estimated Next Month: <strong>{forecast.next_month_units_kwh?.toFixed(0)} kWh</strong> (~<strong>{formatINR(forecast.next_month_bill_inr)}</strong>)
              </div>
              <div className={forecast.anomaly_detected ? 'text-rose-600 font-semibold' : 'text-emerald-600'}>
                {forecast.message}
              </div>
              <div className="text-[11px] font-mono text-slate-500">{forecast.formula}</div>
            </div>
          )}
        </div>
      )}

      {/* Add Bill Form */}
      <form onSubmit={handleSaveBill} className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold">Add Monthly Bill</h2>
          <label className="inline-flex items-center gap-1.5 rounded-xl bg-slate-100 dark:bg-slate-800 px-3 py-1.5 text-xs font-semibold cursor-pointer">
            <Camera className="w-3.5 h-3.5" />
            <span>Scan Bill Photo</span>
            <input type="file" accept="image/png,image/jpeg,image/webp" onChange={handleOcr} className="hidden" />
          </label>
        </div>

        {ocrNote && <p className="text-xs text-amber-700 dark:text-amber-300">{ocrNote}</p>}
        {error && <p className="text-xs text-rose-600">{error}</p>}

        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
          <div>
            <label className="block font-medium mb-1">Billing Month (YYYY-MM)</label>
            <input type="text" required pattern="\d{4}-\d{2}" value={month} onChange={(e) => setMonth(e.target.value)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block font-medium mb-1">Units (kWh)</label>
            <input type="number" min={0} required value={units} onChange={(e) => setUnits(Number(e.target.value) || 0)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block font-medium mb-1">Total Bill (₹)</label>
            <input type="number" min={0} required value={amount} onChange={(e) => setAmount(Number(e.target.value) || 0)} className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm" />
          </div>
        </div>

        {ocrUsed && (
          <label className="flex items-center gap-2 text-xs text-amber-800 dark:text-amber-200">
            <input type="checkbox" checked={ocrConfirmed} onChange={(e) => setOcrConfirmed(e.target.checked)} />
            <span>I reviewed and confirm the OCR-extracted units &amp; amount above.</span>
          </label>
        )}

        <label className="flex items-center gap-2 text-xs text-slate-700 dark:text-slate-300">
          <input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>I give consent to store this electricity bill for my shop audit history (deletable anytime).</span>
        </label>

        <button type="submit" className="inline-flex items-center gap-1.5 rounded-xl bg-teal-600 text-white px-4 py-2 text-xs font-bold hover:bg-teal-700">
          <Plus className="w-4 h-4" />
          <span>Save Bill</span>
        </button>
      </form>

      {/* Saved Bills List */}
      <div className="space-y-2">
        {bills.map((b) => (
          <div key={b.id} className="rounded-xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 px-4 py-3 flex items-center justify-between gap-2 text-xs sm:text-sm">
            <div>
              <div className="font-bold">{b.billing_month} · {formatINR(b.total_bill_inr)}</div>
              <div className="text-xs text-slate-500">
                {b.units_kwh.toFixed(0)} kWh · Source: {b.source} · Tax: {formatINR(b.tax_inr)} · P&amp;G: {formatINR(b.pg_surcharge_inr)}
              </div>
            </div>
            <button type="button" onClick={() => handleDelete(b.id)} aria-label="Delete bill" className="p-2 text-rose-500 hover:bg-rose-50 dark:hover:bg-rose-950/30 rounded-lg">
              <Trash2 className="w-4 h-4" />
            </button>
          </div>
        ))}
      </div>
    </PageTransition>
  );
};
