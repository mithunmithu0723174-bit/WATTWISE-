import React, { useState } from 'react';
import { AlertTriangle, ExternalLink, Sparkles } from 'lucide-react';
import { api } from '../api/client';
import { EnergyFlowDiagram } from '../components/EnergyFlowDiagram';
import { ChartBarReveal, CountUpValue, PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { formatINR, useTranslator } from '../i18n/translations';

const renderInlineBold = (text: string) =>
  text.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
    part.startsWith('**') && part.endsWith('**') ? (
      <strong key={i} className="font-semibold text-slate-900 dark:text-white">
        {part.slice(2, -2)}
      </strong>
    ) : (
      <React.Fragment key={i}>{part}</React.Fragment>
    ),
  );

const FormattedAdvice: React.FC<{ text: string }> = ({ text }) => (
  <div className="rounded-xl bg-slate-50 dark:bg-slate-800/60 p-3.5 text-xs sm:text-sm space-y-1.5 leading-relaxed">
    {text.split('\n').map((line, idx) => {
      const trimmed = line.trim();
      if (!trimmed) return <div key={idx} className="h-1" />;
      if (trimmed.startsWith('### ')) {
        return (
          <h3 key={idx} className="font-bold text-sm sm:text-base text-teal-700 dark:text-teal-300">
            {renderInlineBold(trimmed.slice(4))}
          </h3>
        );
      }
      if (trimmed.startsWith('- ')) {
        return (
          <div key={idx} className="pl-3 flex gap-1.5">
            <span className="text-teal-600 dark:text-teal-400">•</span>
            <span>{renderInlineBold(trimmed.slice(2))}</span>
          </div>
        );
      }
      return <p key={idx}>{renderInlineBold(trimmed)}</p>;
    })}
  </div>
);

export const DashboardPage: React.FC = () => {
  const { lang, audit, loadingAudit, auditError } = useApp();
  const t = useTranslator(lang);
  const [aiText, setAiText] = useState<string | null>(null);
  const [aiMeta, setAiMeta] = useState<{ source: string; model: string | null; fallback_reason: string | null } | null>(null);
  const [aiBusy, setAiBusy] = useState(false);

  if (auditError) {
    return (
      <div className="rounded-2xl border border-rose-300 bg-rose-50 dark:bg-rose-950/40 p-4 text-sm text-rose-700 dark:text-rose-300">
        {auditError}
      </div>
    );
  }

  if (!audit) {
    return (
      <div className="py-12 text-center text-sm text-slate-500">
        {loadingAudit ? 'Running calc/ engine...' : 'Open Setup to calculate your shop audit.'}
      </div>
    );
  }

  const ka = audit.karnataka_bill;
  const solarAnnualSavings = audit.solar.evaluation.cases.solar_only.annual_savings_inr;
  const topAppliances = [...audit.consumption.appliances]
    .sort((a, b) => b.kwh_month - a.kwh_month)
    .slice(0, 6);
  const maxAppKwh = Math.max(1, topAppliances[0]?.kwh_month ?? 1);

  const handleExplain = async () => {
    setAiBusy(true);
    try {
      const res = await api.explainAudit(audit.audit_result);
      setAiText(res.text);
      setAiMeta({ source: res.source, model: res.model, fallback_reason: res.fallback_reason });
    } finally {
      setAiBusy(false);
    }
  };

  return (
    <PageTransition className="space-y-5">
      {/* Unverified FPPCA warning banner if applicable */}
      {ka.unverified_items.length > 0 && (
        <div className="rounded-2xl border border-amber-300 dark:border-amber-800 bg-amber-50 dark:bg-amber-950/30 p-3.5 flex items-start gap-2.5 text-xs sm:text-sm text-amber-900 dark:text-amber-200">
          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-600" />
          <div>
            <strong>{t('unverifiedBadge')}:</strong> {ka.unverified_items.join(', ')} — defaults to ₹0.00/kWh until you enter the exact monthly rate printed on your ESCOM bill.
          </div>
        </div>
      )}

      {/* Top KPI Cards with smooth counting rupee figures */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <div className="text-xs text-slate-500 dark:text-slate-400">{t('monthlyBill')} ({ka.escom})</div>
          <div className="mt-1 text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-white">
            <CountUpValue value={ka.total_bill_rs} prefix="₹" />
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            {audit.reproduction_check
              ? `Match diff ${audit.reproduction_check.diff_pct.toFixed(2)}%`
              : `${ka.financial_year} LT-3(a)`}
          </div>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4">
          <div className="text-xs text-slate-500 dark:text-slate-400">{t('monthlyUnits')}</div>
          <div className="mt-1 text-xl sm:text-2xl font-extrabold text-slate-900 dark:text-white">
            <CountUpValue value={ka.units_kwh} suffix=" kWh" />
          </div>
          <div className="mt-1 text-[11px] text-slate-500">
            Load {ka.sanctioned_load_kw.toFixed(1)} kW · ₹{ka.effective_avg_rate_rs_per_kwh.toFixed(2)}/kWh avg
          </div>
        </div>

        <div className="rounded-2xl border border-rose-200 dark:border-rose-900/60 bg-rose-50/40 dark:bg-rose-950/20 p-4">
          <div className="text-xs text-rose-700 dark:text-rose-300 font-medium">{t('recoverableWaste')}</div>
          <div className="mt-1 text-xl sm:text-2xl font-extrabold text-rose-600 dark:text-rose-400">
            <CountUpValue value={audit.waste.total_waste_rs} prefix="₹" suffix="/mo" />
          </div>
          <div className="mt-1 text-[11px] text-rose-600/80 dark:text-rose-300/80">
            {audit.waste.total_waste_kwh.toFixed(1)} kWh/mo recoverable
          </div>
        </div>

        <div className="rounded-2xl border border-teal-200 dark:border-teal-900/60 bg-teal-50/40 dark:bg-teal-950/20 p-4">
          <div className="text-xs text-teal-700 dark:text-teal-300 font-medium">{t('solarPotential')}</div>
          <div className="mt-1 text-xl sm:text-2xl font-extrabold text-teal-700 dark:text-teal-400">
            <CountUpValue value={solarAnnualSavings} prefix="₹" suffix="/yr" />
          </div>
          <div className="mt-1 text-[11px] text-teal-700/80 dark:text-teal-300/80">
            {audit.solar.sizing.recommended_kwp.toFixed(2)} kWp · DSPV ₹3.11/u export
          </div>
        </div>
      </div>

      {/* Animated Energy-Flow Diagram */}
      <EnergyFlowDiagram flow={audit.energy_flow} />

      {/* Itemized Karnataka Bill Breakdown + Top Consumers */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 space-y-3">
          <h2 className="text-sm sm:text-base font-bold">{t('billBreakdownTitle')}</h2>
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {ka.line_items.map((item) => (
              <div key={item.key} className="py-2.5 flex items-start justify-between gap-2">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-1.5 text-xs sm:text-sm font-semibold">
                    <span>{item.label}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold uppercase ${
                        item.verification_status === 'unverified'
                          ? 'bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300'
                          : 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                      }`}
                    >
                      {item.verification_status}
                    </span>
                    {item.source_url && (
                      <a
                        href={item.source_url}
                        target="_blank"
                        rel="noreferrer"
                        aria-label={`Source for ${item.label}`}
                        className="text-slate-400 hover:text-teal-600"
                      >
                        <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                  <div className="text-[11px] text-slate-500 dark:text-slate-400">{item.formula}</div>
                </div>
                <div className="text-sm font-bold tabular-nums shrink-0">{formatINR(item.amount_rs, 2)}</div>
              </div>
            ))}
          </div>
          <div className="pt-2 border-t border-slate-200 dark:border-slate-700 flex items-center justify-between text-sm font-bold">
            <span>Calculated Total (KERC Rounded)</span>
            <span className="tabular-nums text-teal-700 dark:text-teal-400">{formatINR(ka.total_bill_rs)}</span>
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">
            {t('noTodRule')} {t('noSubsidyRule')}
          </p>
        </section>

        <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 space-y-3">
          <h2 className="text-sm sm:text-base font-bold">Top Energy Consumers (Calibrated calc/)</h2>
          <div className="space-y-3">
            {topAppliances.map((app, i) => (
              <ChartBarReveal
                key={`${app.name}-${i}`}
                label={`${app.name} (${app.category})`}
                valueLabel={`${app.kwh_month.toFixed(0)} kWh · ${formatINR(app.cost_month)}`}
                pct={(app.kwh_month / maxAppKwh) * 100}
                delay={i * 0.05}
              />
            ))}
          </div>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">{audit.consumption.formula}</p>
        </section>
      </div>

      {/* Plain-English Summary (works cleanly with or without GEMINI_API_KEY) */}
      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm sm:text-base font-bold flex items-center gap-2">
            <Sparkles className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            <span>{t('aiSummaryTitle')}</span>
          </h2>
          <button
            type="button"
            disabled={aiBusy}
            onClick={handleExplain}
            className="rounded-xl bg-teal-600 text-white px-3.5 py-2 text-xs font-semibold hover:bg-teal-700 disabled:opacity-60"
          >
            {aiBusy ? 'Generating...' : t('aiExplainBtn')}
          </button>
        </div>
        {aiText ? (
          <div className="space-y-2">
            <FormattedAdvice text={aiText} />
            {aiMeta && (
              <p className="text-[11px] text-slate-500">
                Source: {aiMeta.source}
                {aiMeta.model ? ` (${aiMeta.model})` : ''}
                {aiMeta.fallback_reason ? ` · fallback: ${aiMeta.fallback_reason}` : ''}
              </p>
            )}
          </div>
        ) : (
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Click above for a plain-language summary generated strictly from your computed AuditResult (works offline with no API key).
          </p>
        )}
      </section>
    </PageTransition>
  );
};
