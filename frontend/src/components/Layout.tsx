import React, { useState } from 'react';
import { Link, NavLink, Outlet } from 'react-router-dom';
import {
  Activity,
  BarChart3,
  Bot,
  CalendarClock,
  CheckSquare,
  Flame,
  Home,
  Languages,
  Menu,
  Moon,
  PauseCircle,
  PlayCircle,
  Receipt,
  Settings,
  Shield,
  Sliders,
  Sun,
  UserCircle2,
  X,
  Zap,
} from 'lucide-react';
import { useApp } from '../context/AppContext';
import { useTranslator } from '../i18n/translations';

export const Layout: React.FC = () => {
  const {
    lang,
    setLang,
    theme,
    toggleTheme,
    prefersReducedMotion,
    setManualReducedMotion,
    user,
  } = useApp();
  const t = useTranslator(lang);
  const [drawerOpen, setDrawerOpen] = useState(false);

  const navItems = [
    { to: '/', label: t('navHome'), icon: Home },
    { to: '/setup', label: t('navSetup'), icon: Sliders },
    { to: '/dashboard', label: t('navDashboard'), icon: BarChart3 },
    { to: '/waste', label: t('navWaste'), icon: Flame },
    { to: '/schedule', label: t('navSchedule'), icon: CalendarClock },
    { to: '/solar', label: t('navSolar'), icon: Sun },
    { to: '/action-plan', label: t('navActions'), icon: CheckSquare },
    { to: '/bills', label: t('navBills'), icon: Receipt },
    { to: '/chat', label: t('navChat'), icon: Bot },
    { to: '/auth', label: user ? user.email.split('@')[0] : t('navAuth'), icon: UserCircle2 },
    { to: '/admin', label: t('navAdmin'), icon: Shield },
  ];

  return (
    <div className="min-h-screen flex flex-col bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100 pb-20 md:pb-6">
      {/* Top sticky header */}
      <header className="sticky top-0 z-30 border-b border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-sm">
        <div className="mx-auto max-w-6xl px-3 sm:px-5 h-14 flex items-center justify-between gap-2">
          <Link to="/" className="flex items-center gap-2 font-bold text-base sm:text-lg text-teal-700 dark:text-teal-400 shrink-0">
            <span className="inline-flex items-center justify-center w-8 h-8 rounded-lg bg-teal-600 text-white">
              <Zap className="w-4 h-4" />
            </span>
            <span>{t('appName')}</span>
          </Link>

          {/* Compact mobile-friendly controls */}
          <div className="flex items-center gap-1.5 sm:gap-2">
            <button
              type="button"
              onClick={() => setLang(lang === 'en' ? 'kn' : 'en')}
              aria-label="Toggle language English or Kannada"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1.5 text-xs font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Languages className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
              <span>{lang === 'en' ? 'ಕನ್ನಡ' : 'EN'}</span>
            </button>

            <button
              type="button"
              onClick={toggleTheme}
              aria-label="Toggle light and dark theme"
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {theme === 'dark' ? <Sun className="w-3.5 h-3.5 text-amber-400" /> : <Moon className="w-3.5 h-3.5 text-slate-600" />}
              <span className="hidden sm:inline">{theme === 'dark' ? t('lightMode') : t('darkMode')}</span>
            </button>

            <button
              type="button"
              onClick={() => setManualReducedMotion(!prefersReducedMotion)}
              aria-label="Toggle animations"
              title={prefersReducedMotion ? 'Animations paused' : 'Subtle animations active'}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-200 dark:border-slate-700 px-2 py-1.5 text-xs font-medium hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              {prefersReducedMotion ? (
                <PauseCircle className="w-3.5 h-3.5 text-slate-500" />
              ) : (
                <PlayCircle className="w-3.5 h-3.5 text-teal-600 dark:text-teal-400" />
              )}
              <span className="hidden lg:inline">
                {prefersReducedMotion ? t('reducedMotionOn') : t('reducedMotionOff')}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setDrawerOpen(true)}
              aria-label="Open navigation menu"
              className="md:hidden inline-flex items-center justify-center rounded-lg border border-slate-200 dark:border-slate-700 p-1.5 hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <Menu className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Desktop navigation strip */}
        <nav
          aria-label="Primary navigation"
          className="hidden md:block border-t border-slate-100 dark:border-slate-800/80 bg-slate-50/70 dark:bg-slate-900/70"
        >
          <div className="mx-auto max-w-6xl px-4 flex flex-wrap items-center gap-1 py-1.5">
            {navItems.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `inline-flex items-center gap-1 rounded-lg px-2 py-1 text-xs font-medium whitespace-nowrap transition-colors ${
                    isActive
                      ? 'bg-teal-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-slate-800'
                  }`
                }
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{label}</span>
              </NavLink>
            ))}
          </div>
        </nav>
      </header>

      {/* Main content */}
      <main className="flex-1 mx-auto w-full max-w-6xl px-3 sm:px-5 py-4 sm:py-6">
        <Outlet />
      </main>

      {/* Footer disclaimer */}
      <footer className="hidden md:block mx-auto w-full max-w-6xl px-5 py-4 border-t border-slate-200 dark:border-slate-800 text-xs text-slate-500 dark:text-slate-400">
        {t('footerNote')}
      </footer>

      {/* Mobile bottom tab bar */}
      <nav
        aria-label="Mobile quick tabs"
        className="md:hidden fixed bottom-0 inset-x-0 z-30 border-t border-slate-200 dark:border-slate-800 bg-white/95 dark:bg-slate-900/95 backdrop-blur-sm grid grid-cols-5 h-16"
      >
        {[
          { to: '/dashboard', label: t('navDashboard'), icon: Activity },
          { to: '/setup', label: t('navSetup'), icon: Settings },
          { to: '/waste', label: t('navWaste'), icon: Flame },
          { to: '/solar', label: t('navSolar'), icon: Sun },
        ].map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            className={({ isActive }) =>
              `flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium ${
                isActive ? 'text-teal-600 dark:text-teal-400' : 'text-slate-500 dark:text-slate-400'
              }`
            }
          >
            <Icon className="w-4 h-4" />
            <span className="truncate max-w-[68px]">{label}</span>
          </NavLink>
        ))}
        <button
          type="button"
          onClick={() => setDrawerOpen(true)}
          className="flex flex-col items-center justify-center gap-0.5 text-[11px] font-medium text-slate-500 dark:text-slate-400"
        >
          <Menu className="w-4 h-4" />
          <span>{t('moreMenu')}</span>
        </button>
      </nav>

      {/* Mobile slide-over drawer covering all 11 pages */}
      {drawerOpen && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-xs flex justify-end md:hidden">
          <div className="w-72 max-w-[85vw] bg-white dark:bg-slate-900 h-full p-4 flex flex-col border-l border-slate-200 dark:border-slate-800 overflow-y-auto">
            <div className="flex items-center justify-between pb-3 border-b border-slate-200 dark:border-slate-800">
              <span className="font-bold text-teal-700 dark:text-teal-400">{t('moreMenu')}</span>
              <button type="button" onClick={() => setDrawerOpen(false)} aria-label="Close menu" className="p-1">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="mt-3 space-y-1">
              {navItems.map(({ to, label, icon: Icon }) => (
                <NavLink
                  key={to}
                  to={to}
                  end={to === '/'}
                  onClick={() => setDrawerOpen(false)}
                  className={({ isActive }) =>
                    `flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium ${
                      isActive
                        ? 'bg-teal-600 text-white'
                        : 'text-slate-700 dark:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800'
                    }`
                  }
                >
                  <Icon className="w-4 h-4" />
                  <span>{label}</span>
                </NavLink>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
