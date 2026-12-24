// Approver view (mentor, class in-charge, AHOD, HOD, principal; admins can step in):
// requests waiting at my desk, everyone's queue (admins) and what I've acted on.
import { useCallback, useEffect, useState } from 'react';
import { Ban, Check, Download, Inbox, RefreshCw, X, Zap } from 'lucide-react';
import PageTransition from '../../components/PageTransition.jsx';
import { DashboardHeading } from '../StudentDashboard.jsx';
import {
  AutoChecks, RequestTimeline, StatusBadge, btnGhost, btnPrimary, fmtIst, fmtWaiting, inputCls, whereNow,
} from '../../components/services/requestUi.jsx';
import { servicesApi } from '../../utils/api.js';
import { useAuth } from '../../context/AuthContext.jsx';

function RequestCard({ req, onDone, showActions, canRevoke, selected, onSelect }) {
  const [mode, setMode] = useState(null); // 'approve' | 'reject' | 'revoke'
  const [remarks, setRemarks] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const s = req.student || {};

  const submit = async () => {
    setBusy(true);
    setError('');
    try {
      if (mode === 'approve') await servicesApi.approve(req.id, remarks);
      else if (mode === 'revoke') await servicesApi.revoke(req.id, remarks);
      else await servicesApi.reject(req.id, remarks);
      setMode(null);
      setRemarks('');
      onDone();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="glass rounded-2xl p-5">
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            {onSelect && <input type="checkbox" className="h-4 w-4 accent-cyan-400" checked={selected} onChange={() => onSelect(req.id)} aria-label={`Select ${req.ref_no}, ${s.name}`} />}
            <h3 className="font-bold text-white">{req.doc_name}</h3>
            <StatusBadge status={req.status} />
            {req.overdue && <span className="rounded-full border border-rose-400/40 bg-rose-500/10 px-2 py-0.5 text-[11px] font-semibold text-rose-300">Overdue</span>}
          </div>
          <p className="text-sm text-slate-200">
            <b>{s.name}</b> · {s.roll_no} · {s.department} {['I', 'II', 'III', 'IV'][(s.year || 1) - 1]} Year · Sec {s.section}
          </p>
          <p className="text-sm text-slate-300">
            Purpose: {req.purpose === 'Other' ? req.details.purpose_details : req.purpose}
            {req.details.organization ? ` · ${req.details.organization}` : ''}
            {req.details.location ? `, ${req.details.location}` : ''}
            {req.details.from_date ? ` · ${req.details.from_date} → ${req.details.to_date}` : ''}
            {req.details.copies ? ` · ${req.details.copies} ${req.details.copies === '1' ? 'copy' : 'copies'}` : ''}
            {req.details.delivery ? ` · ${req.details.delivery}` : ''}
            {req.amount > 0 ? ` · fee ₹${req.amount} paid` : ''}
          </p>
          <p className="mt-0.5 font-mono text-[11px] text-slate-500">{req.ref_no} · requested {fmtIst(req.created_at)}</p>
        </div>
        <div className="text-right text-xs">
          <p className="font-semibold text-slate-200">{whereNow(req)}</p>
          {req.status === 'in_review' && <p className={req.overdue ? 'text-rose-300' : 'text-slate-500'}>at this desk {fmtWaiting(req.waiting_hours)}</p>}
        </div>
      </div>

      <RequestTimeline req={req} />
      {req.status === 'in_review' && <div className="mt-3"><AutoChecks auto={req.auto} /></div>}

      {showActions && req.can_act && (
        <div className="mt-4">
          {!mode ? (
            <div className="flex flex-wrap gap-2">
              <button className={btnPrimary} onClick={() => setMode('approve')}><Check size={15} /> Approve</button>
              <button className={`${btnGhost} hover:border-rose-400/50 hover:text-rose-200`} onClick={() => setMode('reject')}><X size={15} /> Reject</button>
            </div>
          ) : (
            <div className="space-y-2 rounded-xl border border-white/10 p-3">
              <textarea className={inputCls} rows={2} maxLength={500} value={remarks} onChange={(e) => setRemarks(e.target.value)}
                placeholder={mode === 'approve' ? 'Remarks (optional)' : 'Reason for rejection — the student will see this'} />
              {error && <p className="text-sm text-rose-300">{error}</p>}
              <div className="flex gap-2">
                <button className={mode === 'approve' ? btnPrimary : `${btnPrimary} bg-rose-400 hover:bg-rose-300`} disabled={busy || (mode === 'reject' && remarks.trim().length < 5)} onClick={submit}>
                  {busy ? 'Saving…' : mode === 'approve' ? 'Confirm approval' : 'Confirm rejection'}
                </button>
                <button className={btnGhost} onClick={() => { setMode(null); setError(''); }}>Cancel</button>
              </div>
            </div>
          )}
        </div>
      )}
      {canRevoke && req.status === 'approved' && mode === 'revoke' && (
        <div className="mt-4 space-y-2 rounded-xl border border-rose-400/30 p-3">
          <p className="text-sm text-slate-200">Cancel this certificate? Its QR code will show &quot;cancelled&quot;, and this can&apos;t be undone.</p>
          <textarea className={inputCls} rows={2} maxLength={500} value={remarks} onChange={(e) => setRemarks(e.target.value)} placeholder="Reason: the student will see this" aria-label="Reason" />
          <div className="flex gap-2">
            <button className={`${btnPrimary} bg-rose-400 hover:bg-rose-300`} disabled={busy || remarks.trim().length < 5} onClick={submit}>{busy ? 'Saving…' : 'Cancel certificate'}</button>
            <button className={btnGhost} onClick={() => { setMode(null); setError(''); }}>Keep it</button>
          </div>
        </div>
      )}
      {error && !(showActions && mode) && <p className="mt-3 text-sm text-rose-300">{error}</p>}
      {canRevoke && req.status === 'approved' && !mode && (
        <button className={`${btnGhost} mr-2 mt-4 hover:border-rose-400/50 hover:text-rose-200`} onClick={() => { setMode('revoke'); setRemarks(''); }}><Ban size={15} /> Cancel certificate</button>
      )}
      {req.status === 'approved' && (
        <button className={`${btnGhost} mt-4`} onClick={() => servicesApi.downloadPdf(req.id, req.ref_no).catch((e) => setError(e.message))}><Download size={15} /> Download PDF</button>
      )}
    </article>
  );
}

/** Whether everyday bonafides may be issued with no approver. The Principal and admins can switch it. */
function AutoIssueSwitch({ rule, canSwitch, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const flip = async () => {
    if (!rule.enabled && !window.confirm('Switch on automatic certificates?\n\nA bonafide that passes every check will be issued at once, with no approver. Your name goes on each one as the person who switched this on.')) return;
    setBusy(true); setError('');
    try { await servicesApi.setAutoIssue(!rule.enabled); await onChanged(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  return (
    <section className="glass mb-4 flex flex-wrap items-center justify-between gap-3 rounded-2xl p-4">
      <div className="min-w-0 flex-1 basis-72">
        <p className="flex items-center gap-2 font-bold text-white"><Zap size={16} className={rule.enabled ? 'text-emerald-300' : 'text-slate-500'} /> Automatic certificates are {rule.enabled ? 'on' : 'off'}</p>
        <p className="text-xs text-slate-400">
          {rule.enabled ? 'An everyday bonafide that passes every check is issued at once.' : 'The HOD approves each everyday bonafide.'} {rule.issued} issued automatically so far.
          {rule.by_name && ` Switched ${rule.enabled ? 'on' : 'off'} by ${rule.by_name} (${rule.by_role}), ${fmtIst(rule.at)}.`}
        </p>
        {error && <p className="text-xs text-rose-300">{error}</p>}
      </div>
      {canSwitch && <button type="button" className={rule.enabled ? btnGhost : btnPrimary} disabled={busy} onClick={flip}>{busy ? 'Saving…' : rule.enabled ? 'Switch off' : 'Switch on'}</button>}
    </section>
  );
}

export default function ApprovalsInbox() {
  const { user } = useAuth();
  const isAdmin = user?.role === 'admin';
  const [tab, setTab] = useState('mine');
  const [inbox, setInbox] = useState(null);
  const [history, setHistory] = useState(null);
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [overview, setOverview] = useState(null);
  const [search, setSearch] = useState('');
  const [picked, setPicked] = useState([]);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    servicesApi.inbox().then((r) => {
      setInbox(r);
      setPicked((p) => p.filter((id) => r.mine.some((x) => x.id === id)));
    }).catch((e) => setError(e.message));
    servicesApi.history().then(setHistory).catch((e) => setError(e.message));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 30000);
    return () => clearInterval(t);
  }, [load]);

  const loadOverview = useCallback(() => servicesApi.overview(search).then(setOverview).catch((e) => setError(e.message)), [search]);
  useEffect(() => {
    const t = setTimeout(loadOverview, 250);
    return () => clearTimeout(t);
  }, [loadOverview]);
  const refresh = () => { load(); loadOverview(); };

  const pick = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  // Requests with a failed check are left for the approver to open and tick one by one
  const clean = (inbox?.mine || []).filter((r) => (r.auto?.checks || []).every((c) => c.ok)).slice(0, 50).map((r) => r.id);
  const approvePicked = async () => {
    if (!window.confirm(`Approve ${picked.length} request${picked.length === 1 ? '' : 's'}?`)) return;
    setBusy(true); setError(''); setNote('');
    try {
      const r = await servicesApi.bulkApprove(picked);
      const missed = r.results.length - r.approved;
      setNote(`${r.approved} approved.${missed ? ` ${missed} had already moved on.` : ''}`);
      setPicked([]);
      refresh();
    } catch (e) { setError(e.message); } finally { setBusy(false); }
  };

  const tabs = [
    { id: 'mine', label: 'Waiting for you', count: inbox?.mine.length },
    ...(isAdmin ? [{ id: 'others', label: "Everyone's queue", count: inbox?.others.length }] : []),
    ...(overview?.oversees && !isAdmin ? [{ id: 'late', label: 'Stuck over 48 h', count: overview.late.length }] : []),
    ...(overview?.oversees ? [{ id: 'issued', label: 'Issued', count: overview.issued_total }] : []),
    { id: 'history', label: 'History', count: history?.length },
  ];
  const list = tab === 'history' ? history : tab === 'late' || tab === 'issued' ? overview?.[tab] : inbox?.[tab];

  return (
    <PageTransition className="mx-auto min-h-screen max-w-5xl px-4 pb-20 pt-28 sm:px-6">
      <DashboardHeading eyebrow="Approvals" title="Certificates waiting for your signature." />
      {error && <p className="mb-4 rounded-lg border border-rose-400/30 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">{error}</p>}

      {note && <p role="status" className="mb-4 rounded-lg border border-emerald-400/30 bg-emerald-500/10 px-3 py-2 text-sm text-emerald-200">{note}</p>}
      {overview?.auto_issue && <AutoIssueSwitch rule={overview.auto_issue} canSwitch={overview.can_switch} onChanged={loadOverview} />}

      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-1 rounded-xl border border-white/10 bg-white/[0.03] p-1">
          {tabs.map((t) => (
            <button key={t.id} onClick={() => setTab(t.id)}
              className={`rounded-lg px-3 py-1.5 text-sm font-semibold transition ${tab === t.id ? 'bg-cyan-400 text-slate-900' : 'text-slate-300 hover:bg-white/5'}`}>
              {t.label}{t.count != null ? ` (${t.count})` : ''}
            </button>
          ))}
        </div>
        <button onClick={refresh} className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-400 hover:text-white">
          <RefreshCw size={13} /> Refresh
        </button>
      </div>
      {tab === 'others' && <p className="mb-3 text-xs text-slate-400">As admin you can act on any step, for example when an approver is on leave. Your action is recorded as an admin override.</p>}

      {tab === 'late' && <p className="mb-3 text-xs text-slate-400">These have waited over 48 hours at another desk in your care. Speak to the person, or ask an admin to change the approver.</p>}
      {tab === 'issued' && <input className={`${inputCls} mb-3 max-w-sm`} value={search} onChange={(e) => setSearch(e.target.value)} maxLength={60} placeholder="Search name, roll no. or reference" aria-label="Search issued certificates" />}
      {tab === 'mine' && inbox?.mine.length > 1 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          <button type="button" className={btnGhost} onClick={() => setPicked(picked.length ? [] : clean)} disabled={!picked.length && !clean.length}>
            {picked.length ? 'Clear selection' : `Select all without warnings (${clean.length})`}
          </button>
          {picked.length > 0 && <button type="button" className={btnPrimary} disabled={busy || picked.length > 50} onClick={approvePicked}><Check size={15} /> {busy ? 'Approving…' : `Approve ${picked.length} selected`}</button>}
        </div>
      )}

      {!list ? <p className="text-sm text-slate-400">Loading…</p>
        : list.length === 0 ? (
          <div className="glass rounded-2xl p-8 text-center text-sm text-slate-400">
            <Inbox className="mx-auto mb-2 h-8 w-8 text-slate-500" />
            {tab === 'history' ? "You haven't acted on any requests yet." : tab === 'issued' ? 'No certificates found.' : 'Nothing waiting. All caught up.'}
          </div>
        ) : (
          <div className="space-y-3">
            {list.map((r) => <RequestCard key={r.id} req={r} onDone={refresh} showActions={tab === 'mine' || tab === 'others'} canRevoke={tab === 'issued'}
              selected={picked.includes(r.id)} onSelect={tab === 'mine' && list.length > 1 ? pick : null} />)}
          </div>
        )}
    </PageTransition>
  );
}
