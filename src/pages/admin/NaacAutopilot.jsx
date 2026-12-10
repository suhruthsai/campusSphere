// NAAC autopilot: binary accreditation checklist with an indicative maturity level (MBGL), the AQAR register and
// generator (compiled from CampusSphere's records, downloadable as Word), and the One Nation One Data check of
// figures filed on AISHE / NIRF / AICTE against CampusSphere's.
import { useCallback, useEffect, useState } from 'react';
import { AlertTriangle, CheckCircle2, CircleDashed, Download, FileText, Loader2, XCircle } from 'lucide-react';
import PageTransition from '../../components/PageTransition.jsx';
import { DashboardHeading } from '../StudentDashboard.jsx';
import { naacApi as api } from '../../utils/api.js';
import { btnGhost, btnPrimary, inputCls } from '../../components/services/requestUi.jsx';

const th = 'py-2 pr-3 text-left text-[11px] font-medium uppercase tracking-wider text-slate-500';
const td = 'py-2 pr-3 text-slate-200';
const Spin = ({ text = 'Loading…' }) => <p className="flex items-center gap-2 text-slate-400"><Loader2 className="animate-spin" size={16} /> {text}</p>;

function Card({ title, note, children, right }) {
  return (
    <section className="glass min-w-0 rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2"><h2 className="section-title">{title}</h2>{right}</div>
      {note && <p className="mb-3 mt-1 text-xs text-slate-400">{note}</p>}
      <div className={note ? '' : 'mt-3'}>{children}</div>
    </section>
  );
}

const CHECK = {
  pass: [CheckCircle2, 'text-emerald-300'], partial: [CircleDashed, 'text-amber-300'], fail: [XCircle, 'text-rose-300'],
};

// ── Binary + maturity ───────────────────────────────────────────────────────────
function Binary() {
  const [d, setD] = useState(null);
  const [err, setErr] = useState('');
  useEffect(() => { api.binary().then(setD).catch((e) => setErr(e.message)); }, []);
  if (err) return <p className="text-rose-300">{err}</p>;
  if (!d) return <Spin text="Running the checks…" />;
  const fails = d.checks.filter((c) => c.status === 'fail').length;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-3">
        <div className="glass rounded-2xl p-5">
          <p className="text-[11px] uppercase tracking-wider text-slate-500">Binary accreditation</p>
          <p className={`mt-1 font-display text-3xl font-bold ${d.binary_ready ? 'text-emerald-300' : 'text-rose-300'}`}>{d.binary_ready ? 'Ready' : 'Not ready'}</p>
          <p className="mt-1 text-xs text-slate-400">{d.binary_ready ? 'No check fails.' : `${fails} check${fails === 1 ? '' : 's'} failing.`}</p>
        </div>
        <div className="glass rounded-2xl p-5">
          <p className="text-[11px] uppercase tracking-wider text-slate-500">Indicative maturity level</p>
          <p className="mt-1 font-display text-3xl font-bold text-cyan-300">{d.indicative_level ? `Level ${d.indicative_level}` : '—'}<span className="text-base text-slate-500"> / 5</span></p>
          <p className="mt-1 text-xs text-slate-400">{d.why}</p>
        </div>
        <div className="glass rounded-2xl p-5">
          <p className="text-[11px] uppercase tracking-wider text-slate-500">Checks</p>
          <p className="mt-1 font-display text-3xl font-bold text-white">{d.checks.filter((c) => c.status === 'pass').length}<span className="text-base text-slate-500"> / {d.checks.length} pass</span></p>
          <p className="mt-1 text-xs text-slate-400">Fix the red ones first: each says how.</p>
        </div>
      </div>
      <Card title="Binary checklist" note="What the new framework is described as relying on: regular quality assurance, annual AQARs, data consistent with national portals, evidence behind every figure.">
        <ul className="space-y-2">
          {d.checks.map((c) => {
            const [Icon, cls] = CHECK[c.status] || CHECK.partial;
            return (
              <li key={c.id} className="flex gap-3 rounded-xl bg-white/5 p-3 text-sm">
                <Icon size={18} className={`mt-0.5 shrink-0 ${cls}`} />
                <div className="min-w-0">
                  <p className="text-slate-100">{c.title} <span className="text-[11px] text-slate-500">· {c.area}</span></p>
                  <p className="text-xs text-slate-400">{c.detail}</p>
                  {c.fix && <p className="mt-1 text-xs text-cyan-200">{c.fix}</p>}
                </div>
              </li>
            );
          })}
        </ul>
      </Card>
      <Card title="Maturity by criterion" note="How much of each criterion is fileable now, and whether its tracked figures improved over the cycle (latest year above the first).">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr><th className={th}>Criterion</th><th className={th}>Fileable</th><th className={th}>Improving</th></tr></thead>
            <tbody>
              {d.criteria.map((c) => (
                <tr key={c.code} className="border-t border-white/5">
                  <td className={td}>{c.code} · {c.title}</td>
                  <td className={td}>
                    <div className="flex items-center gap-2"><div className="h-2 w-32 overflow-hidden rounded-full bg-white/10"><span className="block h-full bg-emerald-400" style={{ width: `${c.fileable_pct}%` }} /></div><span className="text-xs">{c.fileable_pct}%</span></div>
                  </td>
                  <td className={`${td} text-xs`}>{c.tracked ? `${c.improving} of ${c.tracked} metrics` : <span className="text-slate-500">no multi-year values yet</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="mt-3 text-[11px] text-slate-500">{d.note}</p>
      </Card>
    </div>
  );
}

// ── AQAR ────────────────────────────────────────────────────────────────────────
const STATUS = { not_started: 'Not started', draft: 'Draft', approved: 'Approved by IQAC', submitted: 'Submitted to NAAC', published: 'Published' };
const STATUS_CLS = { not_started: 'bg-white/10 text-slate-400', draft: 'bg-sky-400/15 text-sky-200', approved: 'bg-violet-400/15 text-violet-200',
  submitted: 'bg-emerald-400/15 text-emerald-200', published: 'bg-emerald-400/25 text-emerald-100' };

function AqarYear({ year, canManage, onChanged }) {
  const [a, setA] = useState(null);
  const [msg, setMsg] = useState('');
  const [form, setForm] = useState(null);
  const load = useCallback(() => api.aqar(year).then((x) => { setA(x); setForm({ status: x.register.status === 'not_started' ? 'draft' : x.register.status, published_url: x.register.published_url || '', submitted_on: x.register.submitted_on || '', approved_on: x.register.approved_on || '' }); }), [year]);
  useEffect(() => { setA(null); load(); }, [load]);
  if (!a) return <Spin text={`Compiling the ${year} AQAR…`} />;
  const c = a.completeness;
  const save = async () => {
    try {
      await api.setStatus(year, { status: form.status, published_url: form.published_url || null, submitted_on: form.submitted_on || null, approved_on: form.approved_on || null });
      setMsg('Saved'); load(); onChanged();
    } catch (e) { setMsg(e.message); }
  };
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-display text-2xl font-bold text-white">AQAR {year}</h2>
        <span className={`rounded-full px-2.5 py-0.5 text-xs ${STATUS_CLS[a.register.status]}`}>{STATUS[a.register.status]}</span>
        <span className={`text-xs ${a.register.overdue ? 'text-rose-300' : 'text-slate-400'}`}>due {a.due}{a.register.overdue ? ' · overdue' : ''}</span>
        <button className={`${btnPrimary} ml-auto`} onClick={() => api.document(year).catch((e) => setMsg(e.message))}><FileText size={13} className="mr-1 inline" />Word document</button>
      </div>
      {a.demo_data.length > 0 && <p className="flex items-center gap-2 rounded-xl bg-rose-500/10 p-3 text-xs text-rose-200"><AlertTriangle size={14} /> Demonstration data is loaded ({a.demo_data.join(', ')}): the document is marked DRAFT, not for submission.</p>}
      {msg && <p className="text-sm text-cyan-300">{msg}</p>}
      <div className="grid gap-3 sm:grid-cols-4">
        {[['Complete', `${c.percent}%`], ['Quantitative ready', `${c.quantitative_ready} / ${c.quantitative}`], ['Write-ups', `${c.qualitative_written} / ${c.qualitative}`], ['From records (confirm)', c.from_records]].map(([l, v]) => (
          <div key={l} className="glass rounded-2xl p-4"><p className="text-[11px] uppercase tracking-wider text-slate-500">{l}</p><p className="mt-1 font-display text-2xl font-bold text-white">{v}</p></div>
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Part A · IQAC" note={`${a.iqac.meetings.length} IQAC meetings and ${a.iqac.decisions.length} decisions recorded for ${year}; statutory bodies below.`}>
          <ul className="space-y-1.5 text-xs text-slate-300">
            {a.iqac.meetings.map((m) => <li key={m.date}><span className="font-mono text-cyan-300">{m.date}</span> · {m.agenda || 'no agenda'} {!m.minutes && <span className="text-amber-300">· minutes missing</span>}</li>)}
          </ul>
          <div className="mt-3 flex flex-wrap gap-1.5">
            {a.bodies.map((b) => <span key={b.body} className="rounded-md bg-white/5 px-2 py-1 text-[11px] text-slate-300">{b.body} · {b.meetings}</span>)}
          </div>
        </Card>
        <Card title="Part B · by criterion" note="Share of each criterion's metrics with a fileable value or a write-up for this year.">
          <div className="space-y-2">
            {a.criteria.map((cr) => (
              <div key={cr.code} className="grid grid-cols-[1fr_8rem_3rem] items-center gap-2 text-sm">
                <span className="truncate text-slate-200">{cr.code} · {cr.title}</span>
                <div className="h-2 overflow-hidden rounded-full bg-white/10"><span className="block h-full bg-cyan-400" style={{ width: `${cr.completeness.percent}%` }} /></div>
                <span className="text-right text-xs text-slate-400">{cr.completeness.percent}%</span>
              </div>
            ))}
          </div>
        </Card>
      </div>
      <Card title={`Open items before filing (${a.gaps.length})`} note="Exactly what is missing. Figures marked 'from records' are already in Institution records: confirm them in the workspace.">
        <ul className="max-h-72 space-y-1 overflow-y-auto pr-1 text-xs text-slate-300">
          {a.gaps.map((g) => <li key={g} className={g.includes('from records') || g.includes('Institution records') ? 'text-cyan-200' : ''}>• {g}</li>)}
        </ul>
      </Card>
      {a.consistency.problems.length > 0 && (
        <Card title="Portal discrepancies this year" note="NAAC cross-checks these against AISHE / NIRF / AICTE.">
          <ul className="space-y-1 text-xs text-amber-200">{a.consistency.problems.map((p) => <li key={p.field}>• {p.label}: {p.problems.join('; ') || 'filed on a portal, not recorded in CampusSphere'}</li>)}</ul>
        </Card>
      )}
      {canManage && form && (
        <Card title="Register" note="Move the AQAR along as it is approved by the IQAC, filed on the NAAC portal and published on the college website.">
          <div className="grid gap-2 sm:grid-cols-4">
            <select className={inputCls} value={form.status} onChange={(e) => setForm((f) => ({ ...f, status: e.target.value }))}>
              {['draft', 'approved', 'submitted', 'published'].map((s) => <option key={s} value={s}>{STATUS[s]}</option>)}
            </select>
            <label className="text-[11px] text-slate-500">Approved by IQAC on<input type="date" className={inputCls} value={form.approved_on} onChange={(e) => setForm((f) => ({ ...f, approved_on: e.target.value }))} /></label>
            <label className="text-[11px] text-slate-500">Submitted on<input type="date" className={inputCls} value={form.submitted_on} onChange={(e) => setForm((f) => ({ ...f, submitted_on: e.target.value }))} /></label>
            <label className="text-[11px] text-slate-500">Website link<input className={inputCls} value={form.published_url} placeholder="https://…" onChange={(e) => setForm((f) => ({ ...f, published_url: e.target.value }))} /></label>
          </div>
          <button className={`${btnPrimary} mt-3`} onClick={save}>Save</button>
        </Card>
      )}
    </div>
  );
}

function Aqar({ canManage }) {
  const [rows, setRows] = useState(null);
  const [year, setYear] = useState(null);
  const load = useCallback(() => api.register().then((d) => setRows(d.years)), []);
  useEffect(() => { load(); }, [load]);
  if (!rows) return <Spin text="Compiling the AQARs of the cycle…" />;
  return (
    <div className="space-y-5">
      <Card title="AQAR register" note="One Annual Quality Assurance Report per year of the cycle, compiled from CampusSphere. NAAC expects every AQAR filed and published on the website. Due dates default to 31 December after the year ends; the IQAC can change the rule (college fact aqar_due_mmdd).">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr><th className={th}>Year</th><th className={th}>Status</th><th className={th}>Due</th><th className={th}>Compiled</th><th className={th} /></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.year} className={`cursor-pointer border-t border-white/5 hover:bg-white/5 ${year === r.year ? 'bg-white/5' : ''}`} onClick={() => setYear(r.year)}>
                  <td className={`${td} font-mono`}>{r.year}</td>
                  <td className={td}><span className={`rounded-full px-2 py-0.5 text-[11px] ${STATUS_CLS[r.status]}`}>{STATUS[r.status]}</span></td>
                  <td className={`${td} text-xs ${r.overdue ? 'text-rose-300' : 'text-slate-300'}`}>{r.due}{r.overdue ? ' · overdue' : r.status !== 'submitted' && r.status !== 'published' && r.days_left >= 0 ? ` · ${r.days_left} days left` : ''}</td>
                  <td className={td}><div className="flex items-center gap-2"><div className="h-2 w-24 overflow-hidden rounded-full bg-white/10"><span className="block h-full bg-cyan-400" style={{ width: `${r.completeness}%` }} /></div><span className="text-xs text-slate-400">{r.completeness}%</span></div></td>
                  <td className={`${td} text-right text-xs text-cyan-300`}>Open</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      {year && <AqarYear year={year} canManage={canManage} onChanged={load} />}
    </div>
  );
}

// ── Portal check (One Nation One Data) ──────────────────────────────────────────
const ROW_CLS = { mismatch: 'text-rose-300', ours_missing: 'text-amber-300', ok: 'text-emerald-300', not_filed: 'text-slate-400', empty: 'text-slate-600' };
const ROW_LABEL = { mismatch: 'Mismatch', ours_missing: 'Not in CampusSphere', ok: 'Agrees', not_filed: 'Not filed', empty: '—' };

function Portals({ canManage }) {
  const [d, setD] = useState(null);
  const [year, setYear] = useState(null);
  const [edit, setEdit] = useState(null);
  const [msg, setMsg] = useState('');
  const load = useCallback(() => api.filings().then((x) => { setD(x); setYear((y) => y || x.years[0]); }), []);
  useEffect(() => { load(); }, [load]);
  if (!d) return <Spin />;
  const rows = d.rows.filter((r) => r.year === year);
  const save = async () => {
    try {
      const out = Object.entries(edit.values).map(([field, v]) => ({ field, value: v === '' ? null : Number(v) }));
      setMsg((await api.saveFilings({ portal: edit.portal, year, source: edit.source || null, rows: out })).message);
      setEdit(null); load();
    } catch (e) { setMsg(e.message); }
  };
  const startEdit = (portal) => {
    const values = {};
    Object.entries(d.fields).forEach(([k, f]) => { if (f.portals.includes(portal)) values[k] = rows.find((r) => r.field === k)?.filed[portal]?.value ?? ''; });
    setEdit({ portal, values, source: '' });
  };
  const c = d.counts;
  return (
    <div className="space-y-5">
      <div className="grid gap-3 sm:grid-cols-4">
        {[['Agree', c.ok || 0, 'text-emerald-300'], ['Mismatch', c.mismatch || 0, 'text-rose-300'], ['Filed, not here', c.ours_missing || 0, 'text-amber-300'], ['Here, not filed', c.not_filed || 0, 'text-slate-300']].map(([l, v, cls]) => (
          <div key={l} className="glass rounded-2xl p-4"><p className="text-[11px] uppercase tracking-wider text-slate-500">{l} · whole cycle</p><p className={`mt-1 font-display text-3xl font-bold ${cls}`}>{v}</p></div>
        ))}
      </div>
      {d.demo_data && <p className="flex items-center gap-2 rounded-xl bg-amber-400/10 p-3 text-xs text-amber-200"><AlertTriangle size={14} /> Some portal figures are demonstration data (generate_portal_filings.py), not MVSR's filed returns.</p>}
      <div className="flex flex-wrap items-center gap-2">
        {d.years.map((y) => <button key={y} onClick={() => { setYear(y); setEdit(null); }} className={`rounded-full px-3 py-1 text-xs ${y === year ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{y}</button>)}
        {canManage && <span className="ml-auto flex gap-2">{Object.entries(d.portals).map(([k, l]) => <button key={k} className={btnGhost} onClick={() => startEdit(k)}>Record {l} {year}</button>)}</span>}
      </div>
      {msg && <p className="text-sm text-cyan-300">{msg}</p>}
      {edit && (
        <Card title={`${d.portals[edit.portal]} return · ${year}`} note="Type the figures exactly as filed. Leave a box empty to remove a figure.">
          <div className="grid gap-2 sm:grid-cols-3">
            {Object.keys(edit.values).map((k) => (
              <label key={k} className="text-[11px] text-slate-500">{d.fields[k].label}
                <input type="number" min="0" step="any" className={inputCls} value={edit.values[k]} onChange={(e) => setEdit((s) => ({ ...s, values: { ...s.values, [k]: e.target.value } }))} />
              </label>
            ))}
            <label className="text-[11px] text-slate-500 sm:col-span-3">Source (link or reference to the filed return)
              <input className={inputCls} value={edit.source} onChange={(e) => setEdit((s) => ({ ...s, source: e.target.value }))} />
            </label>
          </div>
          <div className="mt-3 flex gap-2"><button className={btnPrimary} onClick={save}>Save</button><button className={btnGhost} onClick={() => setEdit(null)}>Cancel</button></div>
        </Card>
      )}
      <Card title={`Figures · ${year}`} note="CampusSphere's figure comes from the accreditation workspace (Extended Profile), else Institution records. Counts must match exactly; rupee figures within 1%.">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr><th className={th}>Figure</th><th className={th}>CampusSphere</th>{Object.entries(d.portals).map(([k, l]) => <th key={k} className={th}>{l}</th>)}<th className={th}>Check</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.field} className="border-t border-white/5 align-top">
                  <td className={td}>{r.label}</td>
                  <td className={td}>{r.ours ?? '—'}{r.ours_source && <div className="text-[10px] text-slate-500">{r.ours_source}</div>}</td>
                  {Object.keys(d.portals).map((p) => <td key={p} className={`${td} ${r.portals.includes(p) ? '' : 'text-slate-700'}`}>{r.portals.includes(p) ? (r.filed[p]?.value ?? '—') : 'n/a'}</td>)}
                  <td className={`${td} text-xs ${ROW_CLS[r.status]}`}>{ROW_LABEL[r.status]}{r.problems.length > 0 && <div className="text-[10px] text-rose-200/80">{r.problems.join('; ')}</div>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

export default function NaacAutopilot() {
  const [access, setAccess] = useState(null);
  const [tab, setTab] = useState('binary');
  useEffect(() => { api.access().then(setAccess).catch(() => setAccess({ view: false })); }, []);
  if (!access) return null;
  if (!access.view) return <PageTransition className="mx-auto max-w-5xl px-4 pt-28 text-slate-400">The IQAC, the Principal, the accreditation team and management can open the NAAC autopilot.</PageTransition>;
  return (
    <PageTransition className="mx-auto min-h-screen max-w-7xl space-y-5 px-4 pb-20 pt-28 sm:px-6">
      <DashboardHeading eyebrow="NAAC autopilot" title="Binary accreditation, AQARs and portal data" />
      <div className="flex flex-wrap gap-2">
        {[['binary', 'Binary & maturity'], ['aqar', 'AQAR'], ['portals', 'Portal check (One Nation One Data)']].map(([k, l]) => (
          <button key={k} onClick={() => setTab(k)} className={`rounded-full px-4 py-1.5 text-sm ${tab === k ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{l}</button>
        ))}
        <span className="ml-auto self-center text-[11px] text-slate-500"><Download size={11} className="mr-1 inline" />AQARs download as Word, ready for the IQAC to edit</span>
      </div>
      {tab === 'binary' ? <Binary /> : tab === 'aqar' ? <Aqar canManage={access.manage} /> : <Portals canManage={access.manage} />}
    </PageTransition>
  );
}
