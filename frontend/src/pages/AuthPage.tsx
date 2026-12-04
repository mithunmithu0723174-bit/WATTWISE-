import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { Lock, LogOut, Trash2, UserPlus } from 'lucide-react';
import { api } from '../api/client';
import { PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';

export const AuthPage: React.FC = () => {
  const navigate = useNavigate();
  const { user, setUserSession, signOut, districts, lang } = useApp();
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [shopName, setShopName] = useState('Sri Lakshmi Kirana & General Store');
  const [district, setDistrict] = useState('Bengaluru Urban');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setInfo(null);
    try {
      if (mode === 'register') {
        const res = await api.register({
          email,
          password,
          preferred_lang: lang,
          shop_name: shopName,
          district,
        });
        setUserSession(res.user, res.access_token, res.default_shop_id);
        setInfo('Account and starter shop saved to database.');
        navigate('/dashboard');
      } else {
        const res = await api.login({ email, password });
        setUserSession(res.user, res.access_token, res.default_shop_id);
        setInfo('Signed in successfully.');
        navigate('/dashboard');
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteData = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.deleteMyData();
      await signOut();
      setInfo('Your account, shops, bills, and audit history were permanently deleted.');
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Delete failed.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <PageTransition className="max-w-md mx-auto space-y-5">
      <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-5 sm:p-6 shadow-xs">
        <h1 className="text-xl font-bold flex items-center gap-2">
          <Lock className="w-5 h-5 text-teal-600 dark:text-teal-400" />
          {user ? 'Your WattWise Account' : mode === 'login' ? 'Sign In to WattWise' : 'Create Shop Account'}
        </h1>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {user
            ? `Signed in as ${user.email} (${user.role}).`
            : 'Save multiple monthly bills, shop appliances, and forecast history.'}
        </p>

        {error && (
          <div className="mt-3 rounded-xl bg-rose-50 dark:bg-rose-950/50 border border-rose-200 dark:border-rose-800 px-3 py-2 text-xs text-rose-700 dark:text-rose-300">
            {error}
          </div>
        )}
        {info && (
          <div className="mt-3 rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800 px-3 py-2 text-xs text-emerald-700 dark:text-emerald-300">
            {info}
          </div>
        )}

        {user ? (
          <div className="mt-5 space-y-3">
            <button
              type="button"
              onClick={signOut}
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 dark:border-slate-700 py-2.5 text-sm font-semibold hover:bg-slate-100 dark:hover:bg-slate-800"
            >
              <LogOut className="w-4 h-4" />
              <span>Sign Out</span>
            </button>
            <button
              type="button"
              onClick={handleDeleteData}
              disabled={busy}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl border border-rose-300 dark:border-rose-800 text-rose-600 dark:text-rose-400 py-2.5 text-sm font-semibold hover:bg-rose-50 dark:hover:bg-rose-950/30"
            >
              <Trash2 className="w-4 h-4" />
              <span>Delete My Account &amp; All Bills</span>
            </button>
          </div>
        ) : (
          <>
            <div className="mt-4 grid grid-cols-2 rounded-xl bg-slate-100 dark:bg-slate-800 p-1 text-xs font-semibold">
              <button
                type="button"
                onClick={() => setMode('login')}
                className={`rounded-lg py-2 transition-colors ${
                  mode === 'login' ? 'bg-white dark:bg-slate-900 shadow-xs text-teal-700 dark:text-teal-300' : 'text-slate-500'
                }`}
              >
                Log In
              </button>
              <button
                type="button"
                onClick={() => setMode('register')}
                className={`rounded-lg py-2 transition-colors ${
                  mode === 'register' ? 'bg-white dark:bg-slate-900 shadow-xs text-teal-700 dark:text-teal-300' : 'text-slate-500'
                }`}
              >
                Sign Up
              </button>
            </div>

            <form onSubmit={handleSubmit} className="mt-4 space-y-3">
              <div>
                <label className="block text-xs font-medium mb-1">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="shopowner@example.com"
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
                />
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">Password (min 8 chars)</label>
                <input
                  type="password"
                  required
                  minLength={mode === 'register' ? 8 : 1}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
                />
              </div>

              {mode === 'register' && (
                <>
                  <div>
                    <label className="block text-xs font-medium mb-1">Shop Name</label>
                    <input
                      type="text"
                      required
                      value={shopName}
                      onChange={(e) => setShopName(e.target.value)}
                      className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2 text-sm"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-medium mb-1">Karnataka District</label>
                    <select
                      value={district}
                      onChange={(e) => setDistrict(e.target.value)}
                      className="w-full rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2 text-sm"
                    >
                      {(districts.length > 0 ? districts : [{ district: 'Bengaluru Urban', escom: 'BESCOM' }]).map((d) => (
                        <option key={d.district} value={d.district}>
                          {d.district} ({d.escom})
                        </option>
                      ))}
                    </select>
                  </div>
                </>
              )}

              <button
                type="submit"
                disabled={busy}
                className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-teal-600 text-white py-2.5 text-sm font-bold hover:bg-teal-700 disabled:opacity-60"
              >
                <UserPlus className="w-4 h-4" />
                <span>{busy ? 'Please wait...' : mode === 'login' ? 'Log In' : 'Create Account'}</span>
              </button>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Protected with Argon2id hashing, HttpOnly cookies, CSRF checks, and temporary lockout after 5 failed sign-ins.
              </p>
            </form>
          </>
        )}
      </div>
    </PageTransition>
  );
};
