import React from 'react';
import { Flame, Info } from 'lucide-react';
import { ChartBarReveal, CountUpValue, PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';

export const WastePage: React.FC = () => {
  const { lang, audit } = useApp();
  const t = useTranslator(lang);

  if (!audit) return <p className="text-sm text-slate-500">Loading waste audit...</p>;
  const items = audit.waste.items;
  const maxRs = Math.max(1, ...items.map((w) => w.rupees_per_month));

  return (
    <PageTransition className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
            <Flame className="w-5 h-5 text-rose-500" />
            <span>{t('navWaste')}</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">{audit.waste.tod_note}</p>
        </div>

        <div className="rounded-2xl bg-rose-50 dark:bg-rose-950/30 border border-rose-200 dark:border-rose-900 px-4 py-2.5 text-right">
          <div className="text-[11px] font-medium text-rose-700 dark:text-rose-300">Annual Savings Opportunity</div>
          <div className="text-xl font-extrabold text-rose-600 dark:text-rose-400">
            <CountUpValue value={audit.waste.annual_waste_rs} prefix="₹" suffix="/yr" />
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-teal-200 dark:border-teal-900 bg-teal-50/50 dark:bg-teal-950/20 p-3 flex items-center gap-2 text-xs text-teal-800 dark:text-teal-200">
        <Info className="w-4 h-4 shrink-0" />
        <span>
          Numeric after-hours calculation: only waste from hours run after closing and oversized/inefficient hardware is flagged. Essential 24/7 freezers &amp; CCTV are never flagged for total turn-off.
        </span>
      </div>

      <div className="space-y-3">
        {items.length === 0 ? (
          <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 text-center text-sm text-slate-500">
            No significant waste flagged for your current setup!
          </div>
        ) : (
          items.map((w, idx) => (
            <div
              key={`${w.appliance}-${w.issue}-${idx}`}
              className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-2.5"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded-full bg-rose-100 dark:bg-rose-950 text-rose-700 dark:text-rose-300 px-2.5 py-0.5 text-[11px] font-bold">
                    {w.severity}
                  </span>
                  <h2 className="font-bold text-sm sm:text-base">{w.appliance}</h2>
                  <span className="text-xs text-slate-500">({w.issue})</span>
                </div>
                <div className="font-bold text-teal-700 dark:text-teal-400 tabular-nums text-sm">
                  Save {formatINR(w.rupees_per_month)}/mo
                </div>
              </div>

              <ChartBarReveal
                label={`${w.kwh_wasted.toFixed(1)} kWh/mo wasted`}
                valueLabel={`${formatINR(w.rupees_per_month * 12)}/yr`}
                pct={(w.rupees_per_month / maxRs) * 100}
                colorClass="bg-rose-500 dark:bg-rose-400"
                delay={idx * 0.04}
              />

              <p className="text-xs text-slate-700 dark:text-slate-300">
                <strong>Recommended fix:</strong> {w.fix}
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 font-mono">{w.formula}</p>
            </div>
          ))
        )}
      </div>
    </PageTransition>
  );
};
