import React, { useEffect, useRef, useState } from 'react';
import { animate, motion } from 'framer-motion';
import { useApp } from '../context/AppContext';

export const PageTransition: React.FC<{ children: React.ReactNode; className?: string }> = ({
  children,
  className = '',
}) => {
  const { prefersReducedMotion } = useApp();
  if (prefersReducedMotion) {
    return <div className={className}>{children}</div>;
  }
  return (
    <motion.div
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -4 }}
      transition={{ duration: 0.2, ease: 'easeOut' }}
      className={className}
    >
      {children}
    </motion.div>
  );
};

export const CountUpValue: React.FC<{
  value: number;
  prefix?: string;
  suffix?: string;
  decimals?: number;
  className?: string;
}> = ({ value, prefix = '', suffix = '', decimals = 0, className = '' }) => {
  const { prefersReducedMotion } = useApp();
  const safeVal = Number.isFinite(value) ? value : 0;
  const [display, setDisplay] = useState<number>(safeVal);
  const prevRef = useRef<number>(safeVal);

  useEffect(() => {
    if (prefersReducedMotion) {
      prevRef.current = safeVal;
      setDisplay(safeVal);
      return;
    }
    const from = prevRef.current;
    const controls = animate(from, safeVal, {
      duration: 0.42,
      ease: 'easeOut',
      onUpdate: (latest) => setDisplay(latest),
      onComplete: () => {
        prevRef.current = safeVal;
      },
    });
    return () => controls.stop();
  }, [safeVal, prefersReducedMotion]);

  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  }).format(display);

  return (
    <span className={`tabular-nums ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
};

export const ChartBarReveal: React.FC<{
  pct: number;
  colorClass?: string;
  delay?: number;
  label: string;
  valueLabel: string;
  subLabel?: string;
}> = ({ pct, colorClass = 'bg-teal-600 dark:bg-teal-400', delay = 0, label, valueLabel, subLabel }) => {
  const { prefersReducedMotion } = useApp();
  const clamped = Math.max(2, Math.min(100, Number.isFinite(pct) ? pct : 0));

  return (
    <div className="space-y-1">
      <div className="flex items-baseline justify-between gap-2 text-xs sm:text-sm">
        <span className="font-medium text-slate-800 dark:text-slate-200 truncate">{label}</span>
        <span className="font-semibold tabular-nums text-slate-900 dark:text-white shrink-0">
          {valueLabel}
        </span>
      </div>
      <div className="h-2.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800">
        {prefersReducedMotion ? (
          <div className={`h-full rounded-full ${colorClass}`} style={{ width: `${clamped}%` }} />
        ) : (
          <motion.div
            className={`h-full origin-left rounded-full ${colorClass}`}
            initial={{ scaleX: 0, opacity: 0.6 }}
            animate={{ scaleX: 1, opacity: 1 }}
            transition={{ duration: 0.35, delay, ease: 'easeOut' }}
            style={{ width: `${clamped}%` }}
          />
        )}
      </div>
      {subLabel && <p className="text-[11px] text-slate-500 dark:text-slate-400">{subLabel}</p>}
    </div>
  );
};
