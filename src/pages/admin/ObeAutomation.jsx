// Zero-entry OBE: the approvals inbox (course set-ups drafted from the syllabus / by AI, approved in one click or
// applied automatically after the review window), question papers read and tagged automatically, the Exam Cell's
// one-workbook marks import, and the automation engine's status and settings.
import { useCallback, useEffect, useState } from 'react';
import { Bot, Check, CheckCircle2, Clock, Download, FileUp, Loader2, Play, RefreshCw, Sparkles, Upload, X, XCircle } from 'lucide-react';
import { obeApi as api } from '../../utils/api.js';
import { btnGhost, btnPrimary, inputCls, labelCls } from '../../components/services/requestUi.jsx';

const th = 'py-2 pr-3 text-left text-[11px] font-medium uppercase tracking-wider text-slate-500';
const td = 'py-2 pr-3 text-slate-200';
const BLOOMS = ['K1', 'K2', 'K3', 'K4', 'K5', 'K6'];
const SOURCE = {
  syllabus: ['From the official syllabus', 'bg-emerald-400/15 text-emerald-200'],
  ai: ['Drafted by AI', 'bg-violet-400/15 text-violet-200'],
  rules: ['Template', 'bg-white/10 text-slate-300'],
};
const Spin = ({ text = 'Loading…' }) => <p className="flex items-center gap-2 text-sm text-slate-400"><Loader2 className="animate-spin" size={16} /> {text}</p>;

function Card({ title, note, children, right }) {
  return (
    <section className="glass min-w-0 rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2"><h2 className="section-title">{title}</h2>{right}</div>
      {note && <p className="mb-3 mt-1 text-xs text-slate-400">{note}</p>}
      <div className={note ? '' : 'mt-3'}>{children}</div>
    </section>
  );
}

function Sources({ source }) {
  return (
    <span className="flex flex-wrap gap-1">
      {source.split('+').map((s) => <span key={s} className={`rounded-full px-2 py-0.5 text-[11px] ${(SOURCE[s] || SOURCE.rules)[1]}`}>{(SOURCE[s] || [s])[0]}</span>)}
    </span>
  );
}

const days = (iso) => Math.ceil((new Date(iso) - new Date()) / 86400000);

// ── One draft ────────────────────────────────────────────────────────────────────
function DraftCard({ d, fw, onDone }) {
  const [p, setP] = useState(d.payload);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const edit = d.can_edit && d.status === 'pending';
  const strength = (co, o) => p.mapping.find((m) => m.co === co && m.outcome === o)?.strength || 0;
  const setStrength = (co, o, v) => setP((s) => ({ ...s, mapping: [...s.mapping.filter((m) => !(m.co === co && m.outcome === o)), ...(v ? [{ co, outcome: o, strength: v }] : [])] }));
  const setCo = (i, k, v) => setP((s) => ({ ...s, cos: s.cos.map((c, j) => (j === i ? { ...c, [k]: v } : c)) }));
  const toggle = (k, v) => setP((s) => ({ ...s, [k]: s[k].includes(v) ? s[k].filter((x) => x !== v) : [...s[k], v] }));
  const act = async (what) => {
    setBusy(what); setMsg('');
    try {
      if (what === 'approve') await api.approveDraft(d.id, { cos: p.cos, mapping: p.mapping, sdgs: p.sdgs, cep: p.cep });
      if (what === 'reject') await api.rejectDraft(d.id);
      if (what === 'redraft') await api.redraft(d.course.id);
      onDone();
    } catch (e) { setMsg(e.message); } finally { setBusy(''); }
  };
  const left = d.due_at ? days(d.due_at) : null;
  return (
    <li className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-xs text-cyan-300">{d.course.code}</span>
        <span className="font-semibold text-white">{d.course.name}</span>
        <span className="text-xs text-slate-500">{d.course.programme} · sem {d.course.semester} · {d.course.kind} · {d.course.coordinator || 'no coordinator'}</span>
        <Sources source={d.source} />
        {d.status === 'pending' && left !== null && (
          <span className={`ml-auto flex items-center gap-1 text-[11px] ${left <= 2 ? 'text-amber-300' : 'text-slate-400'}`}><Clock size={12} />
            {left > 0 ? `applies itself in ${left} day${left === 1 ? '' : 's'} if not reviewed` : 'applies itself at the next run'}</span>
        )}
        {d.status !== 'pending' && <span className={`ml-auto text-[11px] ${d.status === 'rejected' ? 'text-rose-300' : 'text-emerald-300'}`}>{{ auto_applied: 'Applied without review', approved: 'Approved', rejected: 'Rejected', superseded: 'Replaced by a newer draft' }[d.status] || d.status}</span>}
      </div>
      <ol className="mt-3 space-y-1.5 text-sm">
        {p.cos.map((c, i) => (
          <li key={c.code} className="flex gap-2">
            <span className="w-9 shrink-0 font-mono text-xs text-cyan-300">{c.code}</span>
            {edit && open ? (
              <>
                <textarea rows={2} className={`${inputCls} flex-1 text-xs`} value={c.text} onChange={(e) => setCo(i, 'text', e.target.value)} />
                <select className="h-8 rounded bg-white/5 px-1 text-xs text-violet-200" value={c.bloom || ''} onChange={(e) => setCo(i, 'bloom', e.target.value)}>
                  {BLOOMS.map((b) => <option key={b} value={b}>{b}</option>)}
                </select>
              </>
            ) : <span className="text-slate-200">{c.text} <span className="text-[11px] text-violet-300">{c.bloom}</span></span>}
          </li>
        ))}
      </ol>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-slate-400">
        <span>{p.mapping.length} CO–PO links</span>
        <span>SDGs: {p.sdgs.length ? p.sdgs.join(', ') : '—'}</span>
        <span>Complex problems: {p.cep.length ? p.cep.join(' ') : '—'}</span>
        {d.payload.syllabus && <span>Syllabus: {d.payload.syllabus}</span>}
      </div>
      {open && (
        <div className="mt-3 space-y-3">
          <div className="overflow-x-auto">
            <table className="text-xs">
              <thead><tr><th className={th}>CO</th>{d.outcomes.map((o) => <th key={o.code} className={`${th} text-center`} title={o.title}>{o.code}</th>)}</tr></thead>
              <tbody>
                {p.cos.map((c) => (
                  <tr key={c.code} className="border-t border-white/5">
                    <td className={`${td} font-mono text-cyan-300`}>{c.code}</td>
                    {d.outcomes.map((o) => {
                      const v = strength(c.code, o.code);
                      return (
                        <td key={o.code} className="px-0.5 py-0.5 text-center">
                          {edit ? (
                            <select value={v} onChange={(e) => setStrength(c.code, o.code, Number(e.target.value))} className={`w-9 rounded bg-white/5 text-center ${v ? 'text-white' : 'text-slate-600'}`}>
                              {[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n || '·'}</option>)}
                            </select>
                          ) : <span className={v ? 'text-white' : 'text-slate-600'}>{v || '·'}</span>}
                        </td>
                      );
                    })}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {fw && edit && (
            <div className="grid gap-3 lg:grid-cols-2">
              <div><p className={labelCls}>Complex-problem attributes</p><div className="flex flex-wrap gap-1">{Object.entries(fw.wp).map(([k, t]) => <button key={k} title={t} onClick={() => toggle('cep', k)} className={`rounded px-2 py-0.5 text-[11px] ${p.cep.includes(k) ? 'bg-emerald-400/20 text-emerald-200' : 'bg-white/5 text-slate-500'}`}>{k}</button>)}</div></div>
              <div><p className={labelCls}>SDGs</p><div className="flex flex-wrap gap-1">{Object.entries(fw.sdg).map(([k, t]) => <button key={k} title={t} onClick={() => toggle('sdgs', Number(k))} className={`rounded px-2 py-0.5 text-[11px] ${p.sdgs.includes(Number(k)) ? 'bg-emerald-400/20 text-emerald-200' : 'bg-white/5 text-slate-500'}`}>{k}</button>)}</div></div>
            </div>
          )}
        </div>
      )}
      <div className="mt-3 flex flex-wrap items-center gap-2">
        {edit && <button className={btnPrimary} disabled={!!busy} onClick={() => act('approve')}><Check size={13} className="mr-1 inline" />{busy === 'approve' ? 'Approving…' : 'Approve'}</button>}
        <button className={btnGhost} onClick={() => setOpen((o) => !o)}>{open ? 'Hide details' : edit ? 'Review / edit' : 'Details'}</button>
        {(edit || (d.can_edit && d.status === 'rejected')) && <button className={btnGhost} disabled={!!busy} onClick={() => act('redraft')}><RefreshCw size={12} className="mr-1 inline" />{busy === 'redraft' ? 'Drafting…' : 'Draft again'}</button>}
        {edit && <button className={`${btnGhost} text-rose-300`} disabled={!!busy} onClick={() => act('reject')}><X size={12} className="mr-1 inline" />Reject</button>}
        {d.status === 'rejected' && <span className="text-xs text-slate-400">Not drafted again automatically: set the course up in its course file, or ask for a fresh draft.</span>}
        {msg && <span className="text-xs text-rose-300">{msg}</span>}
      </div>
    </li>
  );
}

export function Approvals({ prog, fw, canManage }) {
  const [mine, setMine] = useState(!canManage);
  const [status, setStatus] = useState('pending');
  const [rows, setRows] = useState(null);
  const load = useCallback(() => { setRows(null); api.drafts({ programme: canManage && !mine ? prog : undefined, mine, status }).then(setRows); }, [prog, mine, status, canManage]);
  useEffect(() => { load(); }, [load]);
  return (
    <Card title="Course set-ups to approve" note="CampusSphere drafts each course's COs (the syllabus's own when it has them), CO–PO mapping, SDGs and complex-problem attributes. Approve in one click; anything not reviewed applies itself after the review window and stays editable."
          right={(
            <div className="flex flex-wrap gap-1.5">
              {canManage && <button onClick={() => setMine((m) => !m)} className={`rounded-full px-3 py-1 text-xs ${mine ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{mine ? 'My courses' : `All of ${prog}`}</button>}
              {[['pending', 'To approve'], ['auto_applied', 'Applied without review'], ['approved', 'Approved'], ['rejected', 'Rejected']].map(([k, l]) => (
                <button key={k} onClick={() => setStatus(k)} className={`rounded-full px-3 py-1 text-xs ${status === k ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{l}</button>
              ))}
            </div>
          )}>
      {!rows ? <Spin /> : rows.length === 0 ? <p className="flex items-center gap-2 text-sm text-emerald-300"><CheckCircle2 size={16} /> Nothing here.</p> : (
        <ul className="space-y-3">{rows.map((d) => <DraftCard key={d.id} d={d} fw={fw} onDone={load} />)}</ul>
      )}
    </Card>
  );
}

// ── Question papers (inside a course file) ──────────────────────────────────────
export function QuestionPapers({ course, cos, onChange }) {
  const [rows, setRows] = useState([]);
  const [form, setForm] = useState({ name: '', kind: 'internal', file: null });
  const [picked, setPicked] = useState(0);                 // bumps after an upload so the file box clears
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const load = useCallback(() => api.papers(course.id).then(setRows).catch(() => {}), [course.id]);
  useEffect(() => { load(); }, [load]);
  const upload = async (e) => {
    e.preventDefault(); setBusy(true); setMsg('');
    try { const p = await api.uploadPaper(course.id, form); setMsg(`${p.name}: ${p.questions.length} questions read and tagged (${p.tagged_by === 'ai' ? 'AI' : 'rules'})`); setForm({ name: '', kind: 'internal', file: null }); setPicked((n) => n + 1); load(); } catch (err) { setMsg(err.message); } finally { setBusy(false); }
  };
  const setQ = (pid, i, k, v) => setRows((rs) => rs.map((p) => (p.id === pid ? { ...p, questions: p.questions.map((q, j) => (j === i ? { ...q, [k]: v } : q)) } : p)));
  const save = async (p) => { try { await api.savePaper(p.id, p.questions.map((q) => ({ ...q, max: q.max ? Number(q.max) : null }))); setMsg(`${p.name}: tags approved`); load(); onChange?.(); } catch (e) { setMsg(e.message); } };
  return (
    <Card title="Question papers" note="Upload the paper as set (PDF, Word or text). CampusSphere reads every question and its marks and tags its CO and Bloom level, so the marks sheet for that assessment needs only roll numbers and marks.">
      {msg && <p className="mb-2 text-sm text-cyan-300">{msg}</p>}
      <div className="space-y-3">
        {rows.map((p) => (
          <div key={p.id} className="rounded-xl bg-white/5 p-3">
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-semibold text-slate-100">{p.name}</span>
              <span className="text-xs text-slate-500">{p.kind === 'external' ? 'SEE' : 'CIE'} · {p.source} · tagged by {p.tagged_by === 'ai' ? 'AI' : 'rules'}</span>
              <span className={`rounded-full px-2 py-0.5 text-[11px] ${p.status === 'approved' ? 'bg-emerald-400/15 text-emerald-200' : 'bg-amber-400/15 text-amber-200'}`}>{p.status === 'approved' ? 'Tags approved' : 'Tagged, used as is'}</span>
              {course.can_edit && <button className={`${btnPrimary} ml-auto`} onClick={() => save(p)}>Approve tags</button>}
              {course.can_edit && <button className="rounded p-1 text-slate-500 hover:text-rose-300" onClick={() => api.removePaper(p.id).then(load)}><X size={14} /></button>}
            </div>
            <table className="mt-2 w-full text-xs">
              <thead><tr><th className={th}>Q</th><th className={th}>Question</th><th className={th}>Marks</th><th className={th}>CO</th><th className={th}>Bloom</th></tr></thead>
              <tbody>
                {p.questions.map((q, i) => (
                  <tr key={q.label} className="border-t border-white/5 align-top">
                    <td className={`${td} font-mono`}>{q.label}</td>
                    <td className={`${td} max-w-xl text-slate-300`}>{q.text}</td>
                    <td className={td}>{course.can_edit ? <input type="number" className="w-14 rounded bg-white/5 px-1 text-xs text-white" value={q.max ?? ''} onChange={(e) => setQ(p.id, i, 'max', e.target.value)} /> : q.max}</td>
                    <td className={td}>{course.can_edit ? <select className="rounded bg-white/5 px-1 text-xs text-cyan-200" value={q.co} onChange={(e) => setQ(p.id, i, 'co', e.target.value)}>{cos.map((c) => <option key={c.code} value={c.code}>{c.code}</option>)}</select> : q.co}</td>
                    <td className={td}>{course.can_edit ? <select className="rounded bg-white/5 px-1 text-xs text-violet-200" value={q.bloom} onChange={(e) => setQ(p.id, i, 'bloom', e.target.value)}>{BLOOMS.map((b) => <option key={b}>{b}</option>)}</select> : q.bloom}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
        {course.can_edit && (
          <form onSubmit={upload} className="grid gap-2 rounded-xl border border-white/10 p-3 sm:grid-cols-4">
            <input className={inputCls} required value={form.name} onChange={(e) => setForm((s) => ({ ...s, name: e.target.value }))} placeholder="CIE-1 / SEE" />
            <select className={inputCls} value={form.kind} onChange={(e) => setForm((s) => ({ ...s, kind: e.target.value }))}><option value="internal">Internal (CIE)</option><option value="external">End-semester (SEE)</option></select>
            <input key={picked} type="file" required accept=".pdf,.docx,.txt" className="text-xs text-slate-300 sm:col-span-2" onChange={(e) => setForm((s) => ({ ...s, file: e.target.files[0] || null }))} />
            <div className="sm:col-span-4"><button className={btnPrimary} disabled={busy}><FileUp size={13} className="mr-1 inline" />{busy ? 'Reading the paper…' : 'Read and tag the paper'}</button></div>
          </form>
        )}
      </div>
    </Card>
  );
}

// ── Exam Cell ────────────────────────────────────────────────────────────────────
export function ExamCell({ prog }) {
  const [f, setF] = useState({ name: 'CIE-1', kind: 'internal', held_on: '', file: null });
  const [res, setRes] = useState(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState('');
  const submit = async (e) => {
    e.preventDefault(); setBusy(true); setMsg('');
    try { setRes(await api.examMarks(f)); } catch (err) { setMsg(err.message); } finally { setBusy(false); }
  };
  return (
    <Card title="Exam Cell · all courses' marks in one workbook" note="One sheet per course code with roll numbers and per-question marks: no CO or Bloom rows. CampusSphere takes each question's CO and Bloom level from the course's tagged question paper, keeps only the totals, and updates attainment for every course at once. Re-uploading an assessment replaces it.">
      <div className="mb-4 flex flex-wrap items-end gap-2">
        <label className="text-[11px] text-slate-500">Assessment<input className={inputCls} value={f.name} onChange={(e) => setF((s) => ({ ...s, name: e.target.value }))} /></label>
        <button className={btnGhost} onClick={() => api.examTemplate(f.name, prog).catch((e) => setMsg(e.message))}><Download size={13} className="mr-1 inline" />Workbook for {f.name} ({prog})</button>
      </div>
      <form onSubmit={submit} className="grid gap-2 rounded-xl border border-white/10 p-3 sm:grid-cols-4">
        <select className={inputCls} value={f.kind} onChange={(e) => setF((s) => ({ ...s, kind: e.target.value }))}><option value="internal">Internal (CIE)</option><option value="external">End-semester (SEE)</option></select>
        <input type="date" className={inputCls} value={f.held_on} onChange={(e) => setF((s) => ({ ...s, held_on: e.target.value }))} />
        <input type="file" required accept=".xlsx" className="text-xs text-slate-300 sm:col-span-2" onChange={(e) => setF((s) => ({ ...s, file: e.target.files[0] || null }))} />
        <div className="sm:col-span-4"><button className={btnPrimary} disabled={busy}><Upload size={13} className="mr-1 inline" />{busy ? 'Importing…' : `Import ${f.name} for every course`}</button></div>
      </form>
      {msg && <p className="mt-2 text-sm text-rose-300">{msg}</p>}
      {res && (
        <div className="mt-4">
          <p className="mb-2 text-sm text-cyan-300">{res.message}</p>
          <ul className="space-y-1 text-xs">
            {res.results.map((r) => <li key={r.sheet} className="flex gap-2">{r.ok ? <CheckCircle2 size={14} className="text-emerald-300" /> : <XCircle size={14} className="text-rose-300" />}<span className="font-mono text-slate-300">{r.sheet}</span><span className="text-slate-400">{r.message}</span></li>)}
          </ul>
        </div>
      )}
    </Card>
  );
}

// ── The engine ───────────────────────────────────────────────────────────────────
const STEP_LABEL = { syllabi: 'Syllabi indexed', offerings: 'Course offerings created', drafts: 'Set-ups drafted', auto_applied: 'Applied without review',
  surveys: 'Surveys', actions: 'Actions planned' };

function fmtStep(v) {
  if (v && typeof v === 'object') return Object.entries(v).map(([k, x]) => `${k.replace(/_/g, ' ')} ${x}`).join(', ') || '—';
  return String(v);
}

export function Automation() {
  const [s, setS] = useState(null);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [form, setForm] = useState(null);
  const load = useCallback(() => api.automation().then((x) => { setS(x); setForm(x.settings); }), []);
  useEffect(() => { load(); }, [load]);
  if (!s) return <Spin />;
  const run = async () => { setBusy('run'); setMsg(''); try { const l = await api.automationRun(); setMsg(l.errors?.length ? `Ran with errors: ${l.errors.join('; ')}` : 'Done'); load(); } catch (e) { setMsg(e.message); } finally { setBusy(''); } };
  const save = async () => { try { await api.automationSettings(form); setMsg('Settings saved'); load(); } catch (e) { setMsg(e.message); } };
  const syllabus = async (file) => { if (!file) return; setBusy('syl'); try { setMsg((await api.uploadSyllabus(file)).message); load(); } catch (e) { setMsg(e.message); } finally { setBusy(''); } };
  const tiles = [
    ['Courses this year', s.courses], ['Set up (COs + mapping)', `${s.set_up} / ${s.courses}`], ['With marks', `${s.with_marks} / ${s.courses}`],
    ['Waiting for approval', s.drafts.pending || 0], ['Applied without review', s.drafts.auto_applied || 0], ['Courses in the syllabus index', s.syllabus_courses],
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className={`flex items-center gap-1 rounded-full px-3 py-1 text-xs ${s.settings.enabled ? 'bg-emerald-400/15 text-emerald-200' : 'bg-white/10 text-slate-400'}`}><Bot size={13} /> Automation {s.settings.enabled ? 'on · runs daily' : 'off'}</span>
        <span className={`flex items-center gap-1 rounded-full px-3 py-1 text-xs ${s.ai ? 'bg-violet-400/15 text-violet-200' : 'bg-amber-400/15 text-amber-200'}`}><Sparkles size={13} /> {s.ai ? 'AI drafting available' : 'No AI key: syllabus and rules only'}</span>
        {s.can_manage && <button className={`${btnPrimary} ml-auto`} disabled={!!busy} onClick={run}><Play size={13} className="mr-1 inline" />{busy === 'run' ? 'Running…' : 'Run now'}</button>}
      </div>
      {msg && <p className="text-sm text-cyan-300">{msg}</p>}
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {tiles.map(([l, v]) => <div key={l} className="glass rounded-2xl p-4"><p className="font-display text-2xl font-bold text-white">{v}</p><p className="text-xs text-slate-400">{l}</p></div>)}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="What it did" note="Every run, newest first. Each step only does what is not done yet, so runs are safe to repeat.">
          {s.runs.length === 0 ? <p className="text-sm text-slate-400">Not run yet.</p> : (
            <ul className="max-h-80 space-y-2 overflow-y-auto pr-1 text-xs">
              {s.runs.map((r) => (
                <li key={r.at} className="rounded-xl bg-white/5 p-3">
                  <p className="font-mono text-cyan-300">{r.at.replace('T', ' ')} UTC · {r.year}</p>
                  {Object.entries(r.steps || {}).map(([k, v]) => <p key={k} className="text-slate-300"><span className="text-slate-500">{STEP_LABEL[k] || k}:</span> {fmtStep(v)}</p>)}
                  {r.errors?.map((e) => <p key={e} className="text-rose-300">{e}</p>)}
                </li>
              ))}
            </ul>
          )}
        </Card>
        <Card title="Settings" note="Semester ends are month-day; course-exit surveys open that many days before and close after the open period.">
          {form && (
            <div className="grid grid-cols-2 gap-2 text-xs">
              {[['enabled', 'Run daily'], ['sync_offerings', 'Create offerings from the timetable'], ['auto_apply', 'Apply unreviewed drafts'], ['surveys', 'Run surveys'], ['auto_actions', 'Plan actions on gaps']].map(([k, l]) => (
                <label key={k} className="flex items-center gap-2 text-slate-300"><input type="checkbox" disabled={!s.can_manage} checked={!!form[k]} onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.checked }))} />{l}</label>
              ))}
              {[['review_days', 'Review window (days)'], ['survey_before_end_days', 'Surveys open, days before semester end'], ['survey_open_days', 'Surveys stay open (days)'], ['survey_late_days', 'Late surveys allowed, days after semester end'], ['max_drafts_per_run', 'Drafts per run']].map(([k, l]) => (
                <label key={k} className="text-slate-500">{l}<input type="number" disabled={!s.can_manage} className={inputCls} value={form[k]} onChange={(e) => setForm((f) => ({ ...f, [k]: Number(e.target.value) }))} /></label>
              ))}
              {[['odd_sem_end', 'Odd semester ends (MM-DD)'], ['even_sem_end', 'Even semester ends (MM-DD)']].map(([k, l]) => (
                <label key={k} className="text-slate-500">{l}<input disabled={!s.can_manage} className={inputCls} value={form[k]} onChange={(e) => setForm((f) => ({ ...f, [k]: e.target.value }))} /></label>
              ))}
              {s.can_manage && <div className="col-span-2"><button className={btnPrimary} onClick={save}>Save settings</button></div>}
            </div>
          )}
        </Card>
      </div>
      {s.can_manage && (
        <Card title="Syllabus books" note="Upload a regulation's syllabus PDF once (e.g. R25 IT, all semesters). Every course in it is indexed with its official COs, which set-up drafts then use instead of AI wording. The college website's syllabi are indexed automatically.">
          <label className={`${btnGhost} inline-flex cursor-pointer items-center`}><Upload size={13} className="mr-1" />{busy === 'syl' ? 'Indexing…' : 'Upload a syllabus PDF'}
            <input type="file" accept=".pdf" className="hidden" onChange={(e) => syllabus(e.target.files[0])} />
          </label>
        </Card>
      )}
    </div>
  );
}
