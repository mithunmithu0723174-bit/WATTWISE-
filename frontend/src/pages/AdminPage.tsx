import React, { useEffect, useState } from 'react';
import { Shield } from 'lucide-react';
import { api } from '../api/client';
import { PageTransition } from '../components/MotionPrimitives';
import { useApp } from '../context/AppContext';
import { useTranslator } from '../i18n/translations';

export const AdminPage: React.FC = () => {
  const { lang, user } = useApp();
  const t = useTranslator(lang);
  const [overview, setOverview] = useState<{
    users: Array<{ id: number; email: string; role: string; is_active: boolean }>;
    tariffs: Array<Record<string, unknown>>;
    fppca: Array<Record<string, unknown>>;
    audit_logs?: Array<{ id: number; actor_user_id: number | null; action: string; target_type: string; target_id: string; created_at: string | null }>;
  } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [escom, setEscom] = useState('BESCOM');
  const [month, setMonth] = useState('2026-11');
  const [rate, setRate] = useState(0);
  const [sourceUrl, setSourceUrl] = useState('https://bescom.karnataka.gov.in/');
  const [statusMsg, setStatusMsg] = useState<string | null>(null);

  const load = async () => {
    try {
      const res = await api.getAdminOverview();
      setOverview(res);
      setErr(null);
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Admin access denied.');
    }
  };

  useEffect(() => {
    if (user?.role === 'admin') load();
  }, [user]);

  const handleFppcaSave = async (e: React.FormEvent) => {
    e.preventDefault();
    setStatusMsg(null);
    try {
      const today = new Date().toISOString().slice(0, 10);
      await api.upsertFppca({
        escom,
        billing_month: month,
        fppca_inr_per_kwh: rate,
        source_url: sourceUrl,
        effective_date: `${month}-01`,
        last_checked_date: today,
        verification_status: 'verified',
      });
      setStatusMsg(`Updated verified FPPCA for ${escom} ${month}.`);
      await load();
    } catch (e) {
      setErr(e instanceof Error ? e.message : 'Update failed.');
    }
  };

  return (
    <PageTransition className="space-y-5">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold flex items-center gap-2">
          <Shield className="w-5 h-5 text-teal-600 dark:text-teal-400" />
          <span>{t('navAdmin')}</span>
        </h1>
        <p className="text-xs sm:text-sm text-slate-500 dark:text-slate-400">
          Protected role-gated tariff, FPPCA citation, and user governance panel.
        </p>
      </div>

      {user?.role !== 'admin' ? (
        <div className="rounded-2xl border border-amber-200 dark:border-amber-800 bg-amber-50/70 dark:bg-amber-950/30 p-5 text-xs sm:text-sm text-amber-900 dark:text-amber-200">
          Admin privileges required. Shop owners only see their own shops (`role === &quot;shop_owner&quot;`). Provision the first admin securely via CLI (`python -m scripts.create_admin --email ...` — no default passwords exist in code).
        </div>
      ) : (
        <>
          {err && <p className="text-xs text-rose-600">{err}</p>}
          {statusMsg && <p className="text-xs text-emerald-600">{statusMsg}</p>}

          <form onSubmit={handleFppcaSave} className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 space-y-3">
            <h2 className="font-bold text-sm">Publish Verified Monthly FPPCA Rate</h2>
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-3 text-xs">
              <select value={escom} onChange={(e) => setEscom(e.target.value)} className="rounded-xl border border-slate-300 dark:border-slate-700 bg-white dark:bg-slate-900 px-3 py-2">
                {['BESCOM', 'MESCOM', 'CESC', 'HESCOM', 'GESCOM'].map((c) => (
                  <option key={c} value={c}>{c}</option>
                ))}
              </select>
              <input type="text" value={month} onChange={(e) => setMonth(e.target.value)} placeholder="YYYY-MM" className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2" />
              <input type="number" step={0.01} value={rate} onChange={(e) => setRate(Number(e.target.value))} placeholder="₹/kWh" className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2" />
              <input type="url" value={sourceUrl} onChange={(e) => setSourceUrl(e.target.value)} placeholder="Official Order URL" className="rounded-xl border border-slate-300 dark:border-slate-700 bg-transparent px-3 py-2" />
            </div>
            <button type="submit" className="rounded-xl bg-teal-600 text-white px-4 py-2 text-xs font-bold">
              Save Verified FPPCA
            </button>
          </form>

          {overview && (
            <div className="rounded-2xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-4 text-xs space-y-2">
              <div className="font-bold text-sm">Seeded DB Tariff Schedules ({overview.tariffs.length}) &amp; Users ({overview.users.length})</div>
              <div className="overflow-x-auto">
                <table className="w-full text-left border-collapse">
                  <thead>
                    <tr className="border-b border-slate-200 dark:border-slate-800">
                      <th className="py-1.5 pr-3">ESCOM</th>
                      <th className="py-1.5 pr-3">Effective</th>
                      <th className="py-1.5 pr-3">Energy (₹/u)</th>
                      <th className="py-1.5 pr-3">Fixed (₹/kW)</th>
                      <th className="py-1.5 pr-3">Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.tariffs.slice(0, 10).map((row, idx) => (
                      <tr key={idx} className="border-b border-slate-100 dark:border-slate-800/60">
                        <td className="py-1.5 pr-3 font-semibold">{String(row.escom)}</td>
                        <td className="py-1.5 pr-3">{String(row.effective_date)}</td>
                        <td className="py-1.5 pr-3">{String(row.energy_rate_inr)}</td>
                        <td className="py-1.5 pr-3">{String(row.fixed_charge_per_kw_inr)}</td>
                        <td className="py-1.5 pr-3">{String(row.verification_status)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="pt-4 font-bold text-sm">Users ({overview.users.length})</div>
              <div className="space-y-2">
                {overview.users.map((u) => (
                  <div key={u.id} className="flex items-center justify-between gap-2 rounded-xl border border-slate-200 dark:border-slate-800 px-3 py-2">
                    <div>
                      <span className="font-semibold">{u.email}</span>{' '}
                      <span className="text-slate-500">({u.role})</span>
                    </div>
                    <button
                      type="button"
                      onClick={async () => {
                        await api.toggleUserActive(u.id, !u.is_active);
                        await load();
                      }}
                      className={`rounded-lg px-2.5 py-1 font-semibold ${
                        u.is_active
                          ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300'
                          : 'bg-rose-100 text-rose-800 dark:bg-rose-950 dark:text-rose-300'
                      }`}
                    >
                      {u.is_active ? 'Active (Disable)' : 'Disabled (Enable)'}
                    </button>
                  </div>
                ))}
              </div>

              {overview.audit_logs && overview.audit_logs.length > 0 && (
                <>
                  <div className="pt-4 font-bold text-sm">Recent Security Audit Log ({overview.audit_logs.length})</div>
                  <div className="max-h-48 overflow-y-auto space-y-1">
                    {overview.audit_logs.slice(0, 20).map((log) => (
                      <div key={log.id} className="flex justify-between gap-2 border-b border-slate-100 dark:border-slate-800/60 py-1 font-mono text-[11px]">
                        <span>{log.action} · {log.target_type}:{log.target_id}</span>
                        <span className="text-slate-400">{log.created_at?.slice(0, 19) ?? ''}</span>
                      </div>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}
        </>
      )}
    </PageTransition>
  );
};
