import React, { useState } from 'react';
import { motion } from 'framer-motion';
import { Sun, Zap, Flame, CheckCircle2 } from 'lucide-react';
import { useApp } from '../context/AppContext';
import { formatINR } from '../i18n/translations';
import type { AuditResponse } from '../types/wattwise';

export const EnergyFlowDiagram: React.FC<{ flow: AuditResponse['energy_flow'] }> = ({ flow }) => {
  const { prefersReducedMotion } = useApp();
  const [selectedNode, setSelectedNode] = useState<'grid' | 'solar' | 'productive' | 'waste'>('waste');

  const topCats = flow.categories.slice(0, 4);
  const wasteShare = flow.grid_kwh > 0 ? Math.round((flow.waste_kwh / flow.grid_kwh) * 100) : 0;
  const prodShare = Math.max(0, 100 - wasteShare);

  const flowStrokeTransition = prefersReducedMotion
    ? undefined
    : { repeat: Infinity, duration: 2.2, ease: 'linear' as const };

  return (
    <div
      data-testid="energy-flow-diagram"
      className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 sm:p-5 shadow-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div>
          <h3 className="text-sm sm:text-base font-semibold text-slate-900 dark:text-white flex items-center gap-2">
            <Zap className="w-4 h-4 text-teal-600 dark:text-teal-400" />
            Shop Energy &amp; Money Flow
          </h3>
          <p className="text-xs text-slate-500 dark:text-slate-400">
            Tap any block to inspect exact kWh &amp; ₹ from calc/
          </p>
        </div>
        <span className="inline-flex items-center rounded-full bg-teal-50 dark:bg-teal-950/60 px-2.5 py-0.5 text-xs font-medium text-teal-700 dark:text-teal-300 border border-teal-200/70 dark:border-teal-800">
          {flow.escom} · LT-3(a) Flat
        </span>
      </div>

      {/* Responsive SVG + Node flow */}
      <div className="grid grid-cols-1 md:grid-cols-11 gap-3 items-center">
        {/* Column 1: Sources */}
        <div className="md:col-span-3 space-y-2.5">
          <button
            type="button"
            onClick={() => setSelectedNode('grid')}
            className={`w-full text-left rounded-xl p-3 border transition-colors ${
              selectedNode === 'grid'
                ? 'border-teal-600 bg-teal-50/70 dark:bg-teal-950/40 dark:border-teal-400'
                : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50'
            }`}
          >
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>{flow.escom} Grid</span>
              <Zap className="w-3.5 h-3.5 text-amber-500" />
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-slate-900 dark:text-white">
              {flow.grid_kwh.toFixed(0)} kWh
            </div>
            <div className="text-xs font-medium text-teal-700 dark:text-teal-300 tabular-nums">
              {formatINR(flow.bill_rs)}/mo
            </div>
          </button>

          <button
            type="button"
            onClick={() => setSelectedNode('solar')}
            className={`w-full text-left rounded-xl p-3 border transition-colors ${
              selectedNode === 'solar'
                ? 'border-amber-500 bg-amber-50/70 dark:bg-amber-950/30 dark:border-amber-400'
                : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50'
            }`}
          >
            <div className="flex items-center justify-between text-xs font-medium text-slate-500 dark:text-slate-400">
              <span>DSPV Solar Potential</span>
              <Sun className="w-3.5 h-3.5 text-amber-500" />
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-slate-900 dark:text-white">
              +{flow.solar_offset_kwh.toFixed(0)} kWh/mo
            </div>
            <div className="text-[11px] text-slate-500 dark:text-slate-400">
              Offset via rooftop PV
            </div>
          </button>
        </div>

        {/* SVG Flow connectors (desktop) */}
        <div className="hidden md:flex md:col-span-1 justify-center">
          <svg viewBox="0 0 60 120" className="w-12 h-28" aria-hidden="true">
            <motion.path
              d="M 4 30 C 30 30, 30 60, 56 60"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeDasharray="6 6"
              className="text-teal-500"
              animate={prefersReducedMotion ? undefined : { strokeDashoffset: [24, 0] }}
              transition={flowStrokeTransition}
            />
            <motion.path
              d="M 4 92 C 30 92, 30 60, 56 60"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeDasharray="5 5"
              className="text-amber-500"
              animate={prefersReducedMotion ? undefined : { strokeDashoffset: [20, 0] }}
              transition={flowStrokeTransition}
            />
          </svg>
        </div>

        {/* Column 2: Shop Equipment Categories */}
        <div className="md:col-span-3 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/40 p-3">
          <div className="text-xs font-semibold uppercase tracking-wide text-slate-500 dark:text-slate-400 mb-2">
            Equipment Split
          </div>
          <div className="space-y-2">
            {topCats.length === 0 ? (
              <p className="text-xs text-slate-500">No appliances added yet</p>
            ) : (
              topCats.map((cat) => (
                <div key={cat.category} className="flex items-center justify-between text-xs gap-2">
                  <span className="truncate font-medium text-slate-700 dark:text-slate-200">
                    {cat.category}
                  </span>
                  <span className="tabular-nums font-semibold text-slate-900 dark:text-white shrink-0">
                    {cat.kwh.toFixed(0)} kWh
                  </span>
                </div>
              ))
            )}
          </div>
        </div>

        {/* SVG Split connectors (desktop) */}
        <div className="hidden md:flex md:col-span-1 justify-center">
          <svg viewBox="0 0 60 120" className="w-12 h-28" aria-hidden="true">
            <motion.path
              d="M 4 60 C 30 60, 30 30, 56 30"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeDasharray="6 6"
              className="text-emerald-500"
              animate={prefersReducedMotion ? undefined : { strokeDashoffset: [24, 0] }}
              transition={flowStrokeTransition}
            />
            <motion.path
              d="M 4 60 C 30 60, 30 92, 56 92"
              fill="none"
              stroke="currentColor"
              strokeWidth="2.5"
              strokeDasharray="6 6"
              className="text-rose-500"
              animate={prefersReducedMotion ? undefined : { strokeDashoffset: [24, 0] }}
              transition={flowStrokeTransition}
            />
          </svg>
        </div>

        {/* Column 3: Productive vs Waste */}
        <div className="md:col-span-3 space-y-2.5">
          <button
            type="button"
            onClick={() => setSelectedNode('productive')}
            className={`w-full text-left rounded-xl p-3 border transition-colors ${
              selectedNode === 'productive'
                ? 'border-emerald-600 bg-emerald-50/70 dark:bg-emerald-950/30 dark:border-emerald-400'
                : 'border-slate-200 dark:border-slate-800 bg-slate-50 dark:bg-slate-800/50'
            }`}
          >
            <div className="flex items-center justify-between text-xs font-medium text-emerald-700 dark:text-emerald-300">
              <span>Productive Shop Use</span>
              <CheckCircle2 className="w-3.5 h-3.5" />
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-slate-900 dark:text-white">
              {flow.productive_kwh.toFixed(0)} kWh ({prodShare}%)
            </div>
          </button>

          <button
            type="button"
            onClick={() => setSelectedNode('waste')}
            className={`w-full text-left rounded-xl p-3 border transition-colors ${
              selectedNode === 'waste'
                ? 'border-rose-600 bg-rose-50/80 dark:bg-rose-950/40 dark:border-rose-400'
                : 'border-rose-200 dark:border-rose-900/60 bg-rose-50/40 dark:bg-rose-950/20'
            }`}
          >
            <div className="flex items-center justify-between text-xs font-medium text-rose-700 dark:text-rose-300">
              <span>Recoverable Waste</span>
              <Flame className="w-3.5 h-3.5" />
            </div>
            <div className="mt-1 text-base font-bold tabular-nums text-rose-700 dark:text-rose-300">
              {flow.waste_kwh.toFixed(0)} kWh ({wasteShare}%)
            </div>
            <div className="text-xs font-semibold tabular-nums text-rose-600 dark:text-rose-400">
              Save {formatINR(flow.waste_rs)}/mo
            </div>
          </button>
        </div>
      </div>

      {/* Selected node insight */}
      <div className="mt-3 rounded-xl bg-slate-50 dark:bg-slate-800/60 px-3 py-2 text-xs text-slate-700 dark:text-slate-300">
        {selectedNode === 'grid' &&
          `Billed grid consumption is ${flow.grid_kwh.toFixed(1)} kWh (${formatINR(flow.bill_rs)}), compared against KERC LT-3(a) calculated total ${formatINR(flow.calculated_bill_rs)}.`}
        {selectedNode === 'solar' &&
          `KERC DSPV rooftop solar (capped at your sanctioned load) can generate ~${flow.solar_offset_kwh.toFixed(0)} kWh/month cleanly.`}
        {selectedNode === 'productive' &&
          `About ${prodShare}% (${flow.productive_kwh.toFixed(1)} kWh) of your shop energy powers core cooling, lighting, and shop operations.`}
        {selectedNode === 'waste' &&
          `WattWise detected ${flow.waste_kwh.toFixed(1)} kWh/month (${formatINR(flow.waste_rs)}/mo) of avoidable waste from after-hours signage/lights or inefficient appliances.`}
      </div>
    </div>
  );
};
