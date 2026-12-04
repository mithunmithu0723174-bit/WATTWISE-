import React from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, CheckCircle2, Flame, ShieldCheck, Sun, Zap } from 'lucide-react';
import { PageTransition, CountUpValue } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { useTranslator } from '../i18n/translations';

export const LandingPage: React.FC = () => {
  const { lang, audit } = useApp();
  const t = useTranslator(lang);
  const sampleSave = audit?.waste.total_waste_rs ?? 3194;
  const escom = audit?.karnataka_bill.escom ?? 'BESCOM';

  return (
    <PageTransition className="space-y-6">
      <section className="rounded-3xl bg-gradient-to-br from-teal-700 via-teal-800 to-slate-900 text-white p-6 sm:p-10 shadow-lg">
        <div className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-xs font-semibold tracking-wide mb-4">
          <ShieldCheck className="w-3.5 h-3.5 text-amber-300" />
          <span>{lang === 'kn' ? 'ಕರ್ನಾಟಕ 5 ESCOM • LT-3(a) ಪರಿಶೀಲಿತ ದರಗಳು' : 'Karnataka 5 ESCOMs · Verified LT-3(a) Orders'}</span>
        </div>

        <h1 className="text-2xl sm:text-4xl font-extrabold tracking-tight leading-tight max-w-2xl">
          {lang === 'kn'
            ? 'ನಿಮ್ಮ ಅಂಗಡಿಯ ವಿದ್ಯುತ್ ಬಿಲ್ ಏಕೆ ಹೆಚ್ಚಾಗಿದೆ ಎಂದು ಕಂಡುಹಿಡಿಯಿರಿ — ಪ್ರತಿ ತಿಂಗಳು ಉಳಿಸಿ'
            : 'See where every rupee on your Karnataka shop electricity bill goes'}
        </h1>

        <p className="mt-3 text-sm sm:text-base text-teal-100 max-w-2xl leading-relaxed">
          {t('tagline')}.{' '}
          {lang === 'kn'
            ? 'ಎಲ್ಲಾ 31 ಜಿಲ್ಲೆಗಳ ಕಿರಾಣಿ ಅಂಗಡಿಗಳು, ಕೆಫೆ, ಸಲೂನ್ ಮತ್ತು ಮೆಡಿಕಲ್ ಶಾಪ್‌ಗಳಿಗೆ ಸೂಕ್ತವಾಗಿದೆ.'
            : 'Built for kirana stores, cafes, salons, and medical shops across all 31 districts.'}
        </p>

        <div className="mt-6 flex flex-wrap items-center gap-3">
          <Link
            to="/dashboard"
            className="inline-flex items-center gap-2 rounded-xl bg-amber-400 text-slate-950 font-bold px-5 py-3 text-sm hover:bg-amber-300 transition-colors"
          >
            <span>{t('tryDemoCta')}</span>
            <ArrowRight className="w-4 h-4" />
          </Link>
          <Link
            to="/setup"
            className="inline-flex items-center gap-2 rounded-xl bg-white/15 text-white font-semibold px-4 py-3 text-sm hover:bg-white/20 transition-colors"
          >
            <span>{t('navSetup')}</span>
          </Link>
          <Link
            to="/auth"
            className="inline-flex items-center gap-2 rounded-xl border border-white/30 text-white font-medium px-4 py-3 text-sm hover:bg-white/10 transition-colors"
          >
            <span>{t('signUpCta')}</span>
          </Link>
        </div>

        {/* Live deterministic highlight */}
        <div className="mt-7 grid grid-cols-2 sm:grid-cols-3 gap-3 border-t border-white/15 pt-5">
          <div>
            <div className="text-xs text-teal-200">{escom} FY2026–27 Energy</div>
            <div className="text-lg sm:text-xl font-bold">₹6.80/kWh + ₹215/kW</div>
          </div>
          <div>
            <div className="text-xs text-teal-200">Sample Kirana Savings</div>
            <div className="text-lg sm:text-xl font-bold text-amber-300">
              <CountUpValue value={sampleSave} prefix="₹" suffix="/mo" />
            </div>
          </div>
          <div className="col-span-2 sm:col-span-1">
            <div className="text-xs text-teal-200">Electricity Tax / Solar</div>
            <div className="text-lg sm:text-xl font-bold">9% Tax · DSPV ₹3.11/u</div>
          </div>
        </div>
      </section>

      <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
          <Zap className="w-6 h-6 text-teal-600 dark:text-teal-400 mb-2" />
          <h2 className="font-bold text-base">
            {lang === 'kn' ? '1. ಅಂಗಡಿ ಬಿಲ್ ವಿವರಣೆ' : '1. Line-by-Line ESCOM Bill Check'}
          </h2>
          <p className="mt-1.5 text-xs sm:text-sm text-slate-600 dark:text-slate-400">
            {lang === 'kn'
              ? 'ವಿದ್ಯುತ್ ಶುಲ್ಕ, ನಿಗದಿತ kW ಶುಲ್ಕ, P&G ಸರ್‌ಚಾರ್ಜ್, ಮಾಸಿಕ FPPCA ಮತ್ತು 9% ವಿದ್ಯುತ್ ತೆರಿಗೆ ವಿವರವಾಗಿ ಪರಿಶೀಲಿಸಿ.'
              : 'Energy charge, Fixed kW charge, P&G surcharge, monthly FPPCA (explicitly marked unverified if missing), and 9% Electricity Tax.'}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
          <Flame className="w-6 h-6 text-rose-500 mb-2" />
          <h2 className="font-bold text-base">
            {lang === 'kn' ? '2. ವ್ಯರ್ಥ ಬಳಕೆ ಪತ್ತೆ' : '2. Real Waste Without Fake Claims'}
          </h2>
          <p className="mt-1.5 text-xs sm:text-sm text-slate-600 dark:text-slate-400">
            {lang === 'kn'
              ? 'ಅಂಗಡಿ ಮುಚ್ಚಿದ ನಂತರದ ಸೈನ್ ಬೋರ್ಡ್ ಮತ್ತು ಹಳೆಯ ಎಸಿ/ಫ್ರೀಜರ್‌ಗಳಿಂದ ಆಗುವ ವ್ಯರ್ಥ ವೆಚ್ಚವನ್ನು ಕಂಡುಹಿಡಿಯಿರಿ.'
              : 'Spots after-hours signboards and old inefficient ACs/freezers — with zero fake Peak-ToD rules on LT-3(a) or Gruha Jyothi promises.'}
          </p>
        </div>

        <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5">
          <Sun className="w-6 h-6 text-amber-500 mb-2" />
          <h2 className="font-bold text-base">
            {lang === 'kn' ? '3. ಸೋಲಾರ್ & 15-ವರ್ಷದ ಲಾಭ' : '3. Sanctioned-Load Capped Solar'}
          </h2>
          <p className="mt-1.5 text-xs sm:text-sm text-slate-600 dark:text-slate-400">
            {lang === 'kn'
              ? 'ನಿಮ್ಮ ಜಿಲ್ಲೆಯ PVGIS ಸೌರ ಶಕ್ತಿ ಹಾಗೂ KERC 2026 ಮಂಜೂರಾದ ಲೋಡ್ ಮಿತಿಯೊಂದಿಗೆ 15-ವರ್ಷದ ಉಳಿತಾಯ ನೋಡಿ.'
              : 'Uses PVGIS solar yield for your Karnataka district plus KERC 2026 DSPV net-metering limits and 15-year cashflow.'}
          </p>
        </div>
      </section>

      <section className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4">
        <div className="space-y-1">
          <div className="flex items-center gap-2 text-sm font-semibold text-teal-700 dark:text-teal-400">
            <CheckCircle2 className="w-4 h-4" />
            <span>Works completely without an AI key</span>
          </div>
          <p className="text-xs text-slate-600 dark:text-slate-400">
            Every formula runs in deterministic Python modules (`calc/`). Add a photo of your bill or pick your district to verify numbers right away.
          </p>
        </div>
        <Link
          to="/setup"
          className="shrink-0 rounded-xl bg-slate-900 dark:bg-teal-600 text-white px-4 py-2.5 text-xs sm:text-sm font-semibold hover:opacity-90"
        >
          {t('navSetup')} →
        </Link>
      </section>
    </PageTransition>
  );
};
