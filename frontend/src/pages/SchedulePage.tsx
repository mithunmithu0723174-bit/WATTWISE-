import React, { useEffect, useState } from 'react';
import { CalendarClock, CheckCircle2 } from 'lucide-react';
import { api } from '../api/client';
import { ChartBarReveal, CountUpValue, PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';
import type { ApplianceItem } from '../types/wattwise';

export const SchedulePage: React.FC = () => {
  const { lang, shop } = useApp();
  const t = useTranslator(lang);
  const [afterApps, setAfterApps] = useState<ApplianceItem[]>(() =>
    shop.appliances.map((a) =>
      a.after_hours > 0 && a.category !== 'Refrigeration'
        ? { ...a, hours_per_day: Math.max(0, Number((a.hours_per_day - a.after_hours).toFixed(1))), after_hours: 0 }
        : { ...a },
    ),
  );
  const [result, setResult] = useState<{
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
  } | null>(null);

  useEffect(() => {
    setAfterApps(
      shop.appliances.map((a) =>
        a.after_hours > 0 && a.category !== 'Refrigeration'
          ? { ...a, hours_per_day: Math.max(0, Number((a.hours_per_day - a.after_hours).toFixed(1))), after_hours: 0 }
          : { ...a },
      ),
    );
  }, [shop.appliances]);

  useEffect(() => {
    if (shop.appliances.length === 0) return;
    let active = true;
    api
      .compareSchedule({
        before_appliances: shop.appliances,
        after_appliances: afterApps,
        district: shop.district,
        sanctioned_load_kw: shop.sanctioned_load_kw,
        billing_month: shop.billing_month,
        operating_days: shop.operating_days,
      })
      .then((res) => {
        if (active) setResult(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, [afterApps, shop.appliances, shop.district, shop.sanctioned_load_kw, shop.billing_month, shop.operating_days]);

  const updateHours = (idx: number, hours: number) => {
    setAfterApps((prev) => {
      const next = [...prev];
      next[idx] = { ...next[idx], hours_per_day: hours, after_hours: Math.min(next[idx].after_hours, hours) };
      return next;
    });
  };

  return (
    <PageTransition className="space-y-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
          <CalendarClock className="w-5 h-5 text-teal-600 dark:text-teal-400" />
          <span>{t('navSchedule')}</span>
        </h1>
        <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
          Test shutting off after-hours signage, lights, or display cooling under your ESCOM flat LT-3(a) rate.
        </p>
      </div>

      {result && (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <div className="text-xs text-slate-500">Current Schedule Cost</div>
            <div className="mt-1 text-xl font-bold">{formatINR(result.before_cost_inr)}/mo</div>
            <div className="text-xs text-slate-400">{result.before_kwh.toFixed(0)} kWh</div>
          </div>
          <div className="rounded-2xl border border-teal-200 dark:border-teal-800 bg-teal-50/40 dark:bg-teal-950/20 p-4">
            <div className="text-xs text-teal-700 dark:text-teal-300">Proposed Monthly Savings</div>
            <div className="mt-1 text-2xl font-extrabold text-teal-700 dark:text-teal-400">
              <CountUpValue value={result.rupees_saved} prefix="₹" suffix="/mo" />
            </div>
            <div className="text-xs text-teal-700/80 dark:text-teal-300/80">{result.kwh_saved.toFixed(1)} kWh saved</div>
          </div>
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
            <div className="text-xs text-slate-500">Annual Impact</div>
            <div className="mt-1 text-xl font-bold text-emerald-600 dark:text-emerald-400">
              {formatINR(result.annual_rupees_saved)}/yr
            </div>
            <div className="text-xs text-slate-400">{result.savings_pct.toFixed(1)}% cut</div>
          </div>
        </div>
      )}

      {result && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
          <ChartBarReveal label="Before Schedule Change" valueLabel={`${result.before_kwh.toFixed(0)} kWh`} pct={100} colorClass="bg-slate-400" />
          <ChartBarReveal
            label="After Proposed Schedule"
            valueLabel={`${result.after_kwh.toFixed(0)} kWh`}
            pct={result.before_kwh > 0 ? (result.after_kwh / result.before_kwh) * 100 : 0}
            colorClass="bg-teal-600"
          />
          <p className="text-[11px] text-slate-500 flex items-center gap-1.5">
            <CheckCircle2 className="w-3.5 h-3.5 text-teal-600" />
            <span>{result.formula}</span>
          </p>
        </div>
      )}

      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
        <h2 className="text-sm font-bold">Adjust Daily Operating Hours</h2>
        {afterApps.map((app, idx) => (
          <div key={`${app.name}-${idx}`} className="space-y-1">
            <div className="flex justify-between text-xs">
              <span className="font-medium">{app.name}</span>
              <span className="tabular-nums font-semibold">
                {app.hours_per_day.toFixed(1)} h/day (was {shop.appliances[idx]?.hours_per_day.toFixed(1)} h)
              </span>
            </div>
            <input
              type="range"
              min={0}
              max={24}
              step={0.5}
              value={app.hours_per_day}
              onChange={(e) => updateHours(idx, Number(e.target.value))}
              className="w-full accent-teal-600"
            />
          </div>
        ))}
      </div>
    </PageTransition>
  );
};
