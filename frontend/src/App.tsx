import React, { Suspense, lazy } from 'react';
import { BrowserRouter, Route, Routes, useLocation } from 'react-router-dom';
import { AnimatePresence } from 'framer-motion';
import { Layout } from './components/Layout';
import { AppProvider } from './context/AppContext';
import { LandingPage } from './pages/LandingPage';

const AuthPage = lazy(() => import('./pages/AuthPage').then((m) => ({ default: m.AuthPage })));
const ShopSetupPage = lazy(() => import('./pages/ShopSetupPage').then((m) => ({ default: m.ShopSetupPage })));
const DashboardPage = lazy(() => import('./pages/DashboardPage').then((m) => ({ default: m.DashboardPage })));
const WastePage = lazy(() => import('./pages/WastePage').then((m) => ({ default: m.WastePage })));
const SchedulePage = lazy(() => import('./pages/SchedulePage').then((m) => ({ default: m.SchedulePage })));
const SolarPage = lazy(() => import('./pages/SolarPage').then((m) => ({ default: m.SolarPage })));
const ActionPlanPage = lazy(() => import('./pages/ActionPlanPage').then((m) => ({ default: m.ActionPlanPage })));
const BillHistoryPage = lazy(() => import('./pages/BillHistoryPage').then((m) => ({ default: m.BillHistoryPage })));
const ChatPage = lazy(() => import('./pages/ChatPage').then((m) => ({ default: m.ChatPage })));
const AdminPage = lazy(() => import('./pages/AdminPage').then((m) => ({ default: m.AdminPage })));

const PageLoader = () => (
  <div className="py-12 text-center text-xs sm:text-sm text-slate-500">Loading page...</div>
);

const AnimatedRoutes: React.FC = () => {
  const location = useLocation();
  return (
    <AnimatePresence mode="wait">
      <Suspense fallback={<PageLoader />}>
        <Routes location={location} key={location.pathname}>
          <Route element={<Layout />}>
            <Route index element={<LandingPage />} />
            <Route path="/auth" element={<AuthPage />} />
            <Route path="/setup" element={<ShopSetupPage />} />
            <Route path="/dashboard" element={<DashboardPage />} />
            <Route path="/waste" element={<WastePage />} />
            <Route path="/schedule" element={<SchedulePage />} />
            <Route path="/solar" element={<SolarPage />} />
            <Route path="/action-plan" element={<ActionPlanPage />} />
            <Route path="/bills" element={<BillHistoryPage />} />
            <Route path="/chat" element={<ChatPage />} />
            <Route path="/admin" element={<AdminPage />} />
          </Route>
        </Routes>
      </Suspense>
    </AnimatePresence>
  );
};

export function App() {
  return (
    <AppProvider>
      <BrowserRouter>
        <AnimatedRoutes />
      </BrowserRouter>
    </AppProvider>
  );
}

export default App;
