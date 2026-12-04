import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { MotionConfig } from 'framer-motion';
import { api, setStoredToken } from '../api/client';
import type {
  AuditResponse,
  AuthUser,
  DistrictMeta,
  Lang,
  PresetShop,
  ShopSetupState,
  Theme,
} from '../types/wattwise';

const DEFAULT_SHOP: ShopSetupState = {
  shop_id: null,
  shop_name: 'Sri Lakshmi Kirana & General Store',
  business_type: 'Kirana / Grocery',
  district: 'Bengaluru Urban',
  sanctioned_load_kw: 5.0,
  billing_month: '2026-11',
  actual_kwh: 1559,
  actual_bill_rs: 13273,
  operating_days: 30,
  open_hours: 14,
  roof_area_sqft: 320,
  fppca_rs_per_kwh: null,
  other_adjustments_rs: 0,
  demand_based_optional: false,
  rural_panchayat_rebate: false,
  tax_base: 'energy_and_fixed',
  appliances: [
    { name: 'Deep Freezer 1 (Ice Cream 300L)', watts: 220, qty: 1, hours_per_day: 24, peak_hours: 4, after_hours: 10, category: 'Refrigeration' },
    { name: 'Deep Freezer 2 (Dairy & Frozen 400L)', watts: 260, qty: 1, hours_per_day: 24, peak_hours: 4, after_hours: 10, category: 'Refrigeration' },
    { name: 'Chest Freezer (Curd & Paneer 250L)', watts: 190, qty: 1, hours_per_day: 24, peak_hours: 4, after_hours: 10, category: 'Refrigeration' },
    { name: 'LED Sign Board (Main)', watts: 180, qty: 1, hours_per_day: 12, peak_hours: 4, after_hours: 6, category: 'Signage' },
  ],
};

interface AppContextValue {
  lang: Lang;
  setLang: (l: Lang) => void;
  theme: Theme;
  toggleTheme: () => void;
  prefersReducedMotion: boolean;
  setManualReducedMotion: (v: boolean) => void;
  user: AuthUser | null;
  setUserSession: (user: AuthUser | null, token: string | null, shopId?: number | null) => void;
  signOut: () => Promise<void>;
  presets: PresetShop[];
  districts: DistrictMeta[];
  shop: ShopSetupState;
  setShop: React.Dispatch<React.SetStateAction<ShopSetupState>>;
  audit: AuditResponse | null;
  loadingAudit: boolean;
  auditError: string | null;
  runAudit: (overrideShop?: ShopSetupState) => Promise<AuditResponse | null>;
  loadPreset: (presetId: string) => Promise<void>;
}

const AppContext = createContext<AppContextValue | null>(null);

export const AppProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [lang, setLangState] = useState<Lang>(() => {
    try {
      return localStorage.getItem('wattwise_lang') === 'kn' ? 'kn' : 'en';
    } catch {
      return 'en';
    }
  });
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const saved = localStorage.getItem('wattwise_theme');
      if (saved === 'dark' || saved === 'light') return saved;
      return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
    } catch {
      return 'light';
    }
  });
  const [osReducedMotion, setOsReducedMotion] = useState<boolean>(() => {
    try {
      return window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    } catch {
      return false;
    }
  });
  const [manualReducedMotion, setManualReducedMotionState] = useState<boolean>(() => {
    try {
      return localStorage.getItem('wattwise_reduced_motion') === 'true';
    } catch {
      return false;
    }
  });

  const [user, setUser] = useState<AuthUser | null>(null);
  const [presets, setPresets] = useState<PresetShop[]>([]);
  const [districts, setDistricts] = useState<DistrictMeta[]>([]);
  const [shop, setShop] = useState<ShopSetupState>(DEFAULT_SHOP);
  const [audit, setAudit] = useState<AuditResponse | null>(null);
  const [loadingAudit, setLoadingAudit] = useState<boolean>(false);
  const [auditError, setAuditError] = useState<string | null>(null);

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark');
    try {
      localStorage.setItem('wattwise_theme', theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    const mq = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    if (!mq) return;
    const handler = (e: MediaQueryListEvent) => setOsReducedMotion(e.matches);
    mq.addEventListener?.('change', handler);
    return () => mq.removeEventListener?.('change', handler);
  }, []);

  const setLang = useCallback((l: Lang) => {
    setLangState(l);
    try {
      localStorage.setItem('wattwise_lang', l);
    } catch {
      // ignore
    }
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  }, []);

  const setManualReducedMotion = useCallback((v: boolean) => {
    setManualReducedMotionState(v);
    try {
      localStorage.setItem('wattwise_reduced_motion', String(v));
    } catch {
      // ignore
    }
  }, []);

  const runAudit = useCallback(
    async (overrideShop?: ShopSetupState): Promise<AuditResponse | null> => {
      const target = overrideShop ?? shop;
      setLoadingAudit(true);
      setAuditError(null);
      try {
        const res = await api.runAudit(target);
        setAudit(res);
        return res;
      } catch (err) {
        setAuditError(err instanceof Error ? err.message : 'Failed to calculate audit.');
        return null;
      } finally {
        setLoadingAudit(false);
      }
    },
    [shop],
  );

  const loadPreset = useCallback(
    async (presetId: string) => {
      const found = presets.find((p) => p.id === presetId);
      if (!found) return;
      const nextShop: ShopSetupState = {
        ...shop,
        shop_name: found.shop_name,
        business_type: found.business_type,
        district: found.district,
        sanctioned_load_kw: found.sanctioned_load_kw,
        billing_month: found.billing_month,
        actual_kwh: found.actual_kwh,
        actual_bill_rs: found.actual_bill_rs,
        operating_days: found.operating_days,
        open_hours: found.open_hours,
        roof_area_sqft: found.roof_area_sqft,
        fppca_rs_per_kwh: null,
        other_adjustments_rs: 0,
        appliances: found.appliances,
      };
      setShop(nextShop);
      await runAudit(nextShop);
    },
    [presets, shop, runAudit],
  );

  const setUserSession = useCallback(
    (nextUser: AuthUser | null, token: string | null, shopId?: number | null) => {
      setUser(nextUser);
      setStoredToken(token);
      if (typeof shopId === 'number') {
        setShop((prev) => ({ ...prev, shop_id: shopId }));
      }
    },
    [],
  );

  const signOut = useCallback(async () => {
    try {
      await api.logout();
    } catch {
      // ignore
    }
    setStoredToken(null);
    setUser(null);
    setShop((prev) => ({ ...prev, shop_id: null }));
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const [presetsRes, distRes, meRes] = await Promise.all([
          api.getPresets(),
          api.getDistricts(),
          api.me().catch(() => ({ authenticated: false, user: null, shops: [] })),
        ]);
        if (!active) return;
        setPresets(presetsRes.presets);
        setDistricts(distRes.districts);

        let initialShop = DEFAULT_SHOP;
        if (presetsRes.presets.length > 0) {
          const p0 = presetsRes.presets[0];
          initialShop = {
            ...DEFAULT_SHOP,
            shop_name: p0.shop_name,
            business_type: p0.business_type,
            district: p0.district,
            sanctioned_load_kw: p0.sanctioned_load_kw,
            billing_month: p0.billing_month,
            actual_kwh: p0.actual_kwh,
            actual_bill_rs: p0.actual_bill_rs,
            operating_days: p0.operating_days,
            open_hours: p0.open_hours,
            roof_area_sqft: p0.roof_area_sqft,
            appliances: p0.appliances,
          };
        }
        if (meRes.authenticated && meRes.user) {
          setUser(meRes.user);
          if (meRes.shops.length > 0) {
            initialShop = { ...initialShop, shop_id: meRes.shops[0].id };
          }
        }
        setShop(initialShop);
        const initialAudit = await api.runAudit(initialShop);
        if (active) setAudit(initialAudit);
      } catch (err) {
        if (active) {
          setAuditError(err instanceof Error ? err.message : 'Unable to reach WattWise API.');
        }
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const prefersReducedMotion = osReducedMotion || manualReducedMotion;

  return (
    <MotionConfig reducedMotion={manualReducedMotion ? 'always' : 'user'}>
      <AppContext.Provider
        value={{
          lang,
          setLang,
          theme,
          toggleTheme,
          prefersReducedMotion,
          setManualReducedMotion,
          user,
          setUserSession,
          signOut,
          presets,
          districts,
          shop,
          setShop,
          audit,
          loadingAudit,
          auditError,
          runAudit,
          loadPreset,
        }}
      >
        {children}
      </AppContext.Provider>
    </MotionConfig>
  );
};

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error('useApp must be used inside AppProvider');
  return ctx;
}
