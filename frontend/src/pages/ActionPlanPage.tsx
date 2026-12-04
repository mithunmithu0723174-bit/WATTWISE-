import React from 'react';
import { CheckSquare, Printer } from 'lucide-react';
import { CountUpValue, PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';

export const ActionPlanPage: React.FC = () => {
  const { lang, audit } = useApp();
  const t = useTranslator(lang);

  if (!audit) return <p className="text-sm text-slate-500">Loading action plan...</p>;
  const actions = audit.audit_result.actions;

  return (
    <PageTransition className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
            <CheckSquare className="w-5 h-5 text-teal-600 dark:text-teal-400" />
            <span>{t('navActions')}</span>
          </h1>
          <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
            Ranked steps from your canonical calc/ AuditResult — exact numbers, zero invented costs.
          </p>
        </div>

        <button
          type="button"
          onClick={() => window.print()}
          className="inline-flex items-center gap-1.5 rounded-xl border border-slate-300 dark:border-slate-700 px-3 py-2 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
        >
          <Printer className="w-3.5 h-3.5" />
          <span>Print Plan</span>
        </button>
      </div>

      <div className="rounded-2xl bg-gradient-to-r from-teal-700 to-emerald-700 text-white p-5 flex items-center justify-between gap-4">
        <div>
          <div className="text-xs text-teal-100">Combined Top Actions Savings</div>
          <div className="text-2xl sm:text-3xl font-extrabold mt-0.5">
            <CountUpValue value={audit.audit_result.total_savings_inr_per_month} prefix="₹" suffix="/month" />
          </div>
        </div>
        <div className="text-right text-xs text-teal-100">
          {actions.length} prioritized actions
        </div>
      </div>

      <div className="space-y-3">
        {actions.map((act) => (
          <div
            key={`${act.rank}-${act.title}`}
            className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-2"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <span className="inline-flex items-center justify-center w-6 h-6 rounded-full bg-teal-600 text-white text-xs font-bold">
                  {act.rank}
                </span>
                <h2 className="font-bold text-sm sm:text-base">{act.headline}</h2>
              </div>
              <span className="rounded-full bg-slate-100 dark:bg-slate-800 px-2.5 py-0.5 text-[11px] font-semibold">
                {act.category}
              </span>
            </div>

            <p className="text-xs text-slate-600 dark:text-slate-300">{act.why}</p>

            <div className="flex flex-wrap gap-4 text-xs pt-1">
              <span>
                Upfront Cost: <strong>{act.cost_inr === null ? 'Varies by model' : act.cost_inr === 0 ? '₹0 (Immediate)' : formatINR(act.cost_inr)}</strong>
              </span>
              <span>
                Annual Savings: <strong className="text-teal-700 dark:text-teal-400">{formatINR(act.annual_savings_inr)}/yr</strong>
              </span>
              {act.payback_months !== null && (
                <span>
                  Payback: <strong>{act.payback_months === 0 ? 'Immediate' : `${act.payback_months} mo`}</strong>
                </span>
              )}
            </div>
            {act.formula && <p className="text-[11px] font-mono text-slate-500">{act.formula}</p>}
          </div>
        ))}
      </div>
    </PageTransition>
  );
};
