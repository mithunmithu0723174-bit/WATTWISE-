import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { BatteryCharging, Info, Sun } from 'lucide-react';
import { api } from '../api/client';
import { CountUpValue, PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';
import type { AuditResponse } from '../types/wattwise';

export const SolarPage: React.FC = () => {
  const { lang, shop, audit, prefersReducedMotion } = useApp();
  const t = useTranslator(lang);
  const [kwp, setKwp] = useState<number>(audit?.solar.sizing.recommended_kwp ?? 3.0);
  const [battKwh, setBattKwh] = useState<number>(6.0);
  const [solarData, setSolarData] = useState<AuditResponse['solar'] | null>(audit?.solar ?? null);

  useEffect(() => {
    if (audit?.solar) {
      setSolarData(audit.solar);
      setKwp(Math.max(0.5, audit.solar.sizing.recommended_kwp || 1.0));
    }
  }, [audit?.solar]);

  useEffect(() => {
    const timer = setTimeout(() => {
      api
        .evaluateSolar({
          district: shop.district,
          monthly_kwh: shop.actual_kwh,
          roof_area_sqft: shop.roof_area_sqft,
          sanctioned_load_kw: shop.sanctioned_load_kw,
          billing_month: shop.billing_month,
          actual_bill_rs: shop.actual_bill_rs,
          system_kwp: kwp,
          battery_kwh: battKwh,
        })
        .then((res) =>
          setSolarData({
            yield_info: res.yield_info,
            sizing: res.sizing,
            evaluation: res.evaluation,
            payback_curve: res.payback_curve,
            dspv_rules: res.dspv_rules,
          }),
        )
        .catch(() => {});
    }, 180);
    return () => clearTimeout(timer);
  }, [kwp, battKwh, shop.district, shop.actual_kwh, shop.roof_area_sqft, shop.sanctioned_load_kw, shop.billing_month, shop.actual_bill_rs]);

  if (!solarData) return <p className="text-sm text-slate-500">Loading solar advisor...</p>;

  const maxAllowed = Math.max(
    1.0,
    Math.min(solarData.sizing.roof_cap_kwp || shop.sanctioned_load_kw, shop.sanctioned_load_kw),
  );
  const cases = solarData.evaluation.cases;
  const curveYears = solarData.payback_curve.years || [];
  const solarSeries = solarData.payback_curve.series?.solar_only || [];
  const battSeries = solarData.payback_curve.series?.solar_plus_battery || [];
  const allVals = [...solarSeries, ...battSeries, 0];
  const minV = Math.min(...allVals);
  const maxV = Math.max(...allVals, 1);
  const toPath = (arr: number[]) =>
    arr
      .map((val, i) => {
        const x = arr.length > 1 ? (i / (arr.length - 1)) * 300 : 0;
        const y = 110 - ((val - minV) / (maxV - minV || 1)) * 96;
        return `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
      })
      .join(' ');

  const zeroY = 110 - ((0 - minV) / (maxV - minV || 1)) * 96;

  return (
    <PageTransition className="space-y-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
          <Sun className="w-5 h-5 text-amber-500" />
          <span>{t('navSolar')}</span>
        </h1>
        <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
          District PVGIS Yield: {solarData.yield_info.yield_kwh_per_kwp_day.toFixed(2)} kWh/kWp/day ({solarData.yield_info.source})
        </p>
      </div>

      <div className="rounded-2xl border border-amber-200 dark:border-amber-900/60 bg-amber-50/70 dark:bg-amber-950/20 p-3.5 text-xs flex items-start gap-2.5 text-amber-900 dark:text-amber-200">
        <Info className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
        <div>
          <strong>KERC DSPV Rules (25.08.2026):</strong> Net metering allowed up to sanctioned load (<strong>{shop.sanctioned_load_kw.toFixed(1)} kW</strong>). Surplus exports settle at <strong>₹{solarData.dspv_rules.export_tariff_dcr_inr_per_kwh.toFixed(2)}/kWh</strong> (DCR). <strong>{t('noSubsidyRule')}</strong>
        </div>
      </div>

      {/* Sliders */}
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 grid grid-cols-1 sm:grid-cols-2 gap-4">
        <div>
          <div className="flex justify-between text-xs font-semibold mb-1">
            <span>System Size (capped ≤ {maxAllowed.toFixed(2)} kWp)</span>
            <span className="tabular-nums text-teal-600 dark:text-teal-400">{Math.min(kwp, maxAllowed).toFixed(1)} kWp</span>
          </div>
          <input
            type="range"
            min={0.5}
            max={maxAllowed}
            step={0.5}
            value={Math.min(kwp, maxAllowed)}
            onChange={(e) => setKwp(Number(e.target.value))}
            className="w-full accent-amber-500"
          />
        </div>
        <div>
          <div className="flex justify-between text-xs font-semibold mb-1">
            <span className="flex items-center gap-1">
              <BatteryCharging className="w-3.5 h-3.5 text-teal-600" /> Battery Size (Case 3)
            </span>
            <span className="tabular-nums text-teal-600 dark:text-teal-400">{battKwh.toFixed(1)} kWh</span>
          </div>
          <input
            type="range"
            min={1}
            max={20}
            step={0.5}
            value={battKwh}
            onChange={(e) => setBattKwh(Number(e.target.value))}
            className="w-full accent-teal-600"
          />
        </div>
      </div>

      {/* 3-Case Comparison Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        {[
          { key: 'no_solar', title: '1. No Solar (Grid Only)', data: cases.no_solar, accent: 'border-slate-200 dark:border-slate-800' },
          { key: 'solar_only', title: '2. Solar Only (DSPV Net)', data: cases.solar_only, accent: 'border-teal-500 ring-1 ring-teal-500/30' },
          { key: 'solar_plus_battery', title: '3. Solar + Battery', data: cases.solar_plus_battery, accent: 'border-amber-400/70' },
        ].map((card) => (
          <div key={card.key} className={`rounded-2xl border ${card.accent} bg-white dark:bg-slate-900 p-4 space-y-2`}>
            <h2 className="font-bold text-sm">{card.title}</h2>
            <div className="text-xl font-extrabold text-teal-700 dark:text-teal-400">
              <CountUpValue value={card.data.annual_savings_inr / 12} prefix="₹" suffix="/mo saved" />
            </div>
            <div className="text-xs text-slate-600 dark:text-slate-300 space-y-1">
              <div>Capex: <strong>{formatINR(card.data.upfront_cost_inr)}</strong></div>
              <div>New Yr-1 Bill: <strong>{formatINR(card.data.annual_bill_inr / 12)}/mo</strong></div>
              <div>Payback: <strong>{card.data.payback_years !== null ? `${card.data.payback_years} yrs` : 'N/A'}</strong></div>
              <div>CO2 Avoided: <strong>{card.data.co2_avoided_kg_yr.toFixed(0)} kg/yr</strong></div>
            </div>
          </div>
        ))}
      </div>

      {/* Animated SVG Payback Curve */}
      {curveYears.length > 1 && (
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <h2 className="font-bold text-sm sm:text-base">Cumulative Net Cashflow Payback Curve</h2>
            <div className="flex items-center gap-3">
              <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-teal-600 inline-block" /> Solar Only</span>
              <span className="inline-flex items-center gap-1"><span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" /> Solar + Battery</span>
            </div>
          </div>
          <svg viewBox="0 0 300 120" className="w-full h-44 overflow-visible" aria-label="15-year solar payback curve">
            <line x1="0" y1={zeroY} x2="300" y2={zeroY} stroke="currentColor" strokeOpacity="0.25" strokeDasharray="3 3" />
            {prefersReducedMotion ? (
              <>
                <path d={toPath(solarSeries)} fill="none" stroke="#0f766e" strokeWidth="2.5" />
                <path d={toPath(battSeries)} fill="none" stroke="#f59e0b" strokeWidth="2" />
              </>
            ) : (
              <>
                <motion.path
                  d={toPath(solarSeries)}
                  fill="none"
                  stroke="#0f766e"
                  strokeWidth="2.5"
                  initial={{ pathLength: 0 }}
                  animate={{ pathLength: 1 }}
                  transition={{ duration: 0.6, ease: 'easeOut' }}
                />
                <motion.path
                  d={toPath(battSeries)}
                  fill="none"
                  stroke="#f59e0b"
                  strokeWidth="2"
                  initial={{ pathLength: 0 }}
                  animate={{ pathLength: 1 }}
                  transition={{ duration: 0.6, delay: 0.1, ease: 'easeOut' }}
                />
              </>
            )}
          </svg>
          <div className="flex justify-between text-[11px] text-slate-400">
            <span>Year 0</span>
            <span>Year {Math.floor((curveYears.length - 1) / 2)}</span>
            <span>Year {curveYears.length - 1}</span>
          </div>
        </div>
      )}
    </PageTransition>
  );
};
