// Outcome-based education: PO / PSO attainment with the actions that close the loop, each course's file (COs,
// CO-PO mapping, assessments imported as per-question totals, course-exit survey, attainment), the programme's
// outcomes and its attainment rules. NBA SAR 2025 criteria 1, 3 and 8 (11 POs of GAPC v4.0, Bloom's levels,
// complex engineering problems, SDGs, direct + indirect PO attainment, suggested actions); NAAC 2.6.
import { useCallback, useEffect, useState } from 'react';
import { ChevronLeft, Download, FileText, Lightbulb, Loader2, Sparkles, Trash2, Upload } from 'lucide-react';
import { Bar, BarChart, CartesianGrid, Cell, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import PageTransition from '../../components/PageTransition.jsx';
import { DashboardHeading } from '../StudentDashboard.jsx';
import { obeApi as api } from '../../utils/api.js';
import { btnGhost, btnPrimary, inputCls, labelCls } from '../../components/services/requestUi.jsx';
import { Approvals, Automation, ExamCell, QuestionPapers } from './ObeAutomation.jsx';

const th = 'py-2 pr-3 text-left text-[11px] font-medium uppercase tracking-wider text-slate-500';
const td = 'py-2 pr-3 text-slate-200';
const tip = { background: 'var(--surface-solid)', border: '1px solid var(--border)', borderRadius: 12, fontSize: 11 };
const fmt = (v) => (v === null || v === undefined ? '—' : Number(v).toFixed(2));
const lvlCls = (v, target = 2) => (v === null || v === undefined ? 'text-slate-500' : v >= target ? 'text-emerald-300' : 'text-amber-300');

function Card({ title, note, children, right }) {
  return (
    <section className="glass min-w-0 rounded-2xl p-5">
      <div className="flex flex-wrap items-start justify-between gap-2"><h2 className="section-title">{title}</h2>{right}</div>
      {note && <p className="mb-3 mt-1 text-xs text-slate-400">{note}</p>}
      <div className={note ? '' : 'mt-3'}>{children}</div>
    </section>
  );
}

// ── PO / PSO attainment ─────────────────────────────────────────────────────────
function Attainment({ prog, years, onOpenCourse, canManage }) {
  const [year, setYear] = useState(null);
  const [r, setR] = useState(null);
  const [actions, setActions] = useState([]);
  const [msg, setMsg] = useState('');
  const [tick, setTick] = useState(0);
  useEffect(() => { setR(null); api.attainment(prog, year).then((x) => { setR(x); if (!year) setYear(x.year); }); }, [prog, year, tick]);
  const loadActions = useCallback(() => api.actions(prog).then(setActions), [prog]);
  useEffect(() => { loadActions(); }, [loadActions]);
  const adopt = async (g) => {
    try {
      await api.addAction({ programme: prog, year: r.year, outcome: g.outcome, attained: g.attainment, target: g.target,
                            observation: g.observation, action: g.action, responsible: `Programme Assessment Committee (${prog})`, status: 'planned' });
      setMsg(`${g.outcome}: action recorded`); loadActions();
    } catch (e) { setMsg(e.message); }
  };
  if (!r) return <p className="flex items-center gap-2 text-slate-400"><Loader2 className="animate-spin" size={16} /> Loading…</p>;
  const target = r.settings.po_target;
  const pos = r.outcomes.filter((o) => o.kind === 'PO');
  const psos = r.outcomes.filter((o) => o.kind === 'PSO');
  // a verdict is only as good as its coverage: say how many courses and outcomes it rests on
  const measured = r.courses.filter((c) => c.average !== null && c.average !== undefined).length;
  const unmeasured = r.outcomes.filter((o) => o.attainment === null || o.attainment === undefined).map((o) => o.code);
  const partial = measured < r.courses.length || unmeasured.length > 0;
  const verdict = r.courses.length === 0 ? 'No courses recorded for this year.'
    : r.gaps.length ? `${r.gaps.length} below target${partial ? ' so far' : ''}.`
    : measured === 0 ? 'No course has marks yet.'
    : partial ? 'None below target so far.' : 'All at or above target.';
  const coverage = partial && r.courses.length ? ` Based on ${measured} of ${r.courses.length} courses with marks${unmeasured.length ? `; not yet measured: ${unmeasured.join(', ')}` : ''}.` : '';
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        {years.map((y) => <button key={y} onClick={() => setYear(y)} className={`rounded-full px-3 py-1 text-xs ${y === r.year ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{y}</button>)}
        <button className={`${btnGhost} ml-auto`} onClick={() => api.sarTables(prog, r.year).catch((e) => setMsg(e.message))}><Download size={13} className="mr-1 inline" />SAR tables (Excel)</button>
      </div>
      {msg && <p className="text-sm text-cyan-300">{msg}</p>}
      <Card title={`PO and PSO attainment · ${r.year}`} note={`On a 0–3 scale. Final = ${Math.round(r.settings.po_direct_weight * 100)}% direct (every mapped CO of the year's ${r.courses.length} courses) + ${100 - Math.round(r.settings.po_direct_weight * 100)}% indirect (exit, alumni and employer surveys). Target ${target}. ${verdict}${coverage}`}>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={[...pos, ...psos]} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="var(--surface-2)" />
              <XAxis dataKey="code" tick={{ fontSize: 10, fill: '#64748b' }} />
              <YAxis domain={[0, 3]} tick={{ fontSize: 10, fill: '#64748b' }} />
              <Tooltip contentStyle={tip} formatter={(v) => [fmt(v), 'Attainment']} labelFormatter={(c) => `${c} · ${r.outcomes.find((o) => o.code === c)?.title || ''}`} />
              <ReferenceLine y={target} stroke="#F59E0B" strokeDasharray="4 4" />
              <Bar dataKey="attainment" radius={[5, 5, 0, 0]}>
                {[...pos, ...psos].map((o) => <Cell key={o.code} fill={o.attainment === null ? '#334155' : o.met ? (o.kind === 'PSO' ? '#7B61FF' : '#00E5FF') : '#F59E0B'} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      </Card>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Direct and indirect" note="Direct from course outcomes; indirect from stakeholder surveys rated 1–5, scaled to 0–3.">
          <div className="max-h-[26rem] overflow-y-auto pr-1">
            <table className="w-full text-sm">
              <thead><tr><th className={th}>Outcome</th><th className={th}>Direct</th><th className={th}>Indirect</th><th className={th}>Final</th></tr></thead>
              <tbody>
                {r.outcomes.map((o) => (
                  <tr key={o.code} className="border-t border-white/5">
                    <td className={td}><span className="font-mono text-cyan-300">{o.code}</span> <span className="text-xs text-slate-400">{o.title}</span></td>
                    <td className={td}>{fmt(o.direct)}</td>
                    <td className={td} title={Object.entries(o.surveys || {}).map(([k, v]) => `${k} ${v.mean}/5 (${v.responses})`).join(', ')}>{fmt(o.indirect)}</td>
                    <td className={`${td} font-semibold ${lvlCls(o.attainment, target)}`}>{fmt(o.attainment)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Suggested actions" note="Drafted from the gaps: the courses that weigh most on each outcome and attain it least. The Programme Assessment Committee decides; adopting one records it as a planned action (SAR 2025 criterion 8.1).">
          {r.suggestions.length === 0 ? <p className="text-sm text-slate-400">{!r.courses.length ? 'No courses recorded for this year.' : partial ? `No measured PO or PSO is below target so far (${measured} of ${r.courses.length} courses have marks).` : 'No PO or PSO is below target this year.'}</p> : (
            <ul className="space-y-3 text-sm">
              {r.suggestions.map((g) => {
                const done = actions.some((a) => a.year === r.year && a.outcome === g.outcome);
                return (
                  <li key={g.outcome} className="rounded-xl bg-white/5 p-3">
                    <p className="flex flex-wrap items-center gap-2"><Lightbulb size={14} className="text-amber-300" /><span className="font-mono text-amber-200">{g.outcome}</span>
                      <span className="text-xs text-slate-400">{fmt(g.attainment)} against {fmt(g.target)}</span>
                      {canManage && (done ? <span className="ml-auto text-[11px] text-emerald-300">Action recorded</span>
                        : <button className={`${btnGhost} ml-auto`} onClick={() => adopt(g)}>Adopt as action</button>)}</p>
                    <p className="mt-1 text-xs text-slate-300">{g.observation}</p>
                    <p className="mt-1 text-xs text-slate-400"><span className="text-slate-500">Suggested:</span> {g.action}</p>
                    {g.courses.length > 0 && <div className="mt-2 flex flex-wrap gap-1.5">{g.courses.map((c) => <button key={c.id} onClick={() => onOpenCourse(c.id)} className="rounded-md bg-white/5 px-2 py-0.5 text-[11px] text-cyan-200 hover:bg-white/10">{c.code} · {fmt(c.attainment)}</button>)}</div>}
                  </li>
                );
              })}
            </ul>
          )}
        </Card>
        <Card title="Courses behind the year" note="Each course's contribution to the POs it maps to. Open one for its course file.">
          <div className="max-h-[26rem] overflow-y-auto pr-1">
            <table className="w-full text-sm">
              <thead><tr><th className={th}>Course</th><th className={th}>Sem</th><th className={th}>CO avg</th><th className={th}>POs</th></tr></thead>
              <tbody>
                {r.courses.map((c) => (
                  <tr key={c.id} className="cursor-pointer border-t border-white/5 hover:bg-white/5" onClick={() => onOpenCourse(c.id)}>
                    <td className={td}>{c.name}<div className="font-mono text-[11px] text-slate-500">{c.code}</div></td>
                    <td className={td}>{c.semester}</td>
                    <td className={`${td} ${lvlCls(c.average, target)}`}>{fmt(c.average)}</td>
                    <td className={`${td} text-xs text-slate-400`}>{Object.keys(c.po).length}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title="Closing the loop" note="What was done about each PO / PSO below target, and the effect the next year (SAR 2025 criterion 8.1).">
          {actions.length === 0 ? <p className="text-sm text-slate-400">No actions recorded yet.</p> : (
            <ul className="space-y-3 text-sm">
              {actions.map((a) => (
                <li key={a.id} className="rounded-xl bg-white/5 p-3">
                  <p className="flex flex-wrap items-center gap-2 text-slate-200">
                    <span className="font-mono text-cyan-300">{a.outcome}</span>
                    <span className="text-xs text-slate-400">{a.year} · {fmt(a.attained)} against {fmt(a.target)}</span>
                    <span className={`ml-auto rounded-full px-2 py-0.5 text-[11px] ${a.status === 'done' ? 'bg-emerald-400/15 text-emerald-300' : 'bg-amber-400/15 text-amber-200'}`}>{a.status.replace('_', ' ')}</span>
                  </p>
                  <p className="mt-1 text-xs text-slate-400"><span className="text-slate-500">Found:</span> {a.observation}</p>
                  <p className="mt-1 text-xs text-slate-300"><span className="text-slate-500">Done:</span> {a.action}</p>
                  {a.result && <p className="mt-1 text-xs text-emerald-300">{a.result}</p>}
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <PoSurveys prog={prog} year={r.year} outcomes={r.outcomes} canManage={canManage} onSaved={() => setTick((t) => t + 1)} />
    </div>
  );
}

const SOURCES = [['exit', 'Programme exit'], ['alumni', 'Alumni'], ['employer', 'Employer']];

function PoSurveys({ prog, year, outcomes, canManage, onSaved }) {
  const [rows, setRows] = useState({});
  const [msg, setMsg] = useState('');
  useEffect(() => {
    api.poSurveys(prog, year).then((d) => {
      const m = {};
      d.rows.forEach((x) => { m[`${x.outcome}|${x.source}`] = { mean: x.mean, responses: x.responses }; });
      setRows(m);
    });
  }, [prog, year]);
  const set = (key, k, v) => setRows((s) => ({ ...s, [key]: { ...(s[key] || { responses: 0 }), [k]: v } }));
  const save = async () => {
    const out = [];
    outcomes.forEach((o) => SOURCES.forEach(([src]) => {
      const v = rows[`${o.code}|${src}`];
      if (v) out.push({ outcome: o.code, source: src, responses: Number(v.responses) || 0, mean: v.mean === '' || v.mean === null ? null : Number(v.mean) });
    }));
    try { setMsg((await api.savePoSurveys({ programme: prog, year, rows: out })).message); onSaved(); } catch (e) { setMsg(e.message); }
  };
  return (
    <Card title={`Stakeholder surveys · ${year}`} note="Indirect attainment: mean rating (1–5) of each outcome in the programme exit, alumni and employer surveys, with the number of responses."
          right={canManage && <button className={btnPrimary} onClick={save}>Save surveys</button>}>
      {msg && <p className="mb-2 text-sm text-cyan-300">{msg}</p>}
      <div className="overflow-x-auto">
        <table className="text-sm">
          <thead><tr><th className={th}>Outcome</th>{SOURCES.map(([k, l]) => <th key={k} className={th}>{l} (mean · n)</th>)}</tr></thead>
          <tbody>
            {outcomes.map((o) => (
              <tr key={o.code} className="border-t border-white/5">
                <td className={`${td} font-mono text-cyan-300`}>{o.code}</td>
                {SOURCES.map(([src]) => {
                  const key = `${o.code}|${src}`;
                  const v = rows[key] || {};
                  return (
                    <td key={src} className="py-1 pr-3">
                      {canManage ? (
                        <span className="flex gap-1">
                          <input type="number" min="1" max="5" step="0.01" value={v.mean ?? ''} onChange={(e) => set(key, 'mean', e.target.value)} className="w-16 rounded bg-white/5 px-1.5 py-0.5 text-xs text-white" placeholder="—" />
                          <input type="number" min="0" value={v.responses ?? ''} onChange={(e) => set(key, 'responses', e.target.value)} className="w-14 rounded bg-white/5 px-1.5 py-0.5 text-xs text-slate-300" placeholder="n" />
                        </span>
                      ) : <span className="text-xs text-slate-300">{v.mean ? `${v.mean} · ${v.responses}` : '—'}</span>}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

// ── SAR 2025 coverage: mapping, complex problems, SDGs, capstones, Bloom mix ─────
const BLOOM_COLORS = { K1: '#64748b', K2: '#94a3b8', K3: '#00E5FF', K4: '#38bdf8', K5: '#7B61FF', K6: '#a78bfa' };

function Quality({ prog, years, onOpen }) {
  const [year, setYear] = useState(null);
  const [q, setQ] = useState(null);
  useEffect(() => { setQ(null); api.quality(prog, year).then((x) => { setQ(x); if (!year) setYear(x.year); }); }, [prog, year]);
  if (!q) return <p className="flex items-center gap-2 text-slate-400"><Loader2 className="animate-spin" size={16} /> Loading…</p>;
  const bloom = Object.entries(q.bloom).map(([k, v]) => ({ k, v }));
  const lower = (q.bloom.K1 || 0) + (q.bloom.K2 || 0);
  const tiles = [
    ['Courses mapped to POs', `${q.mapped_pct}%`, 'SAR 1.4'], ['Complex-problem courses', q.cep_courses, 'SAR 1.5'],
    ['Courses mapped to SDGs', `${q.sdg_courses} · ${q.sdgs.length} SDGs`, 'SAR 1.6'], ['Capstones with complex problems', `${q.capstones_cep} of ${q.capstones}`, 'SAR 2.3'],
    ['Marks on K1–K2 questions', q.bloom_tagged_courses ? `${lower.toFixed(0)}%` : '—', 'SAR 3.1'], ['COs never assessed', q.unassessed_cos, 'SAR 3.1'],
  ];
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2">{years.map((y) => <button key={y} onClick={() => setYear(y)} className={`rounded-full px-3 py-1 text-xs ${y === q.year ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{y}</button>)}</div>
      <div className="grid gap-3 sm:grid-cols-3 lg:grid-cols-6">
        {tiles.map(([l, v, c]) => (
          <div key={l} className="glass rounded-2xl p-4"><p className="text-[11px] uppercase tracking-wider text-slate-500">{c}</p><p className="mt-1 font-display text-2xl font-bold text-white">{v}</p><p className="text-xs text-slate-400">{l}</p></div>
        ))}
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <Card title="Bloom mix of the marks" note={`Average over the ${q.bloom_tagged_courses} courses whose question papers carry Bloom levels. NBA looks for higher-order (K3–K6) questions.`}>
          {bloom.length === 0 ? <p className="text-sm text-slate-400">No Bloom-tagged questions yet: add the Bloom row to the marks sheets.</p> : (
            <div className="h-56">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={bloom} margin={{ top: 5, right: 10, left: -20, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--surface-2)" />
                  <XAxis dataKey="k" tick={{ fontSize: 10, fill: '#64748b' }} />
                  <YAxis tick={{ fontSize: 10, fill: '#64748b' }} unit="%" />
                  <Tooltip contentStyle={tip} formatter={(v) => [`${v}%`, 'Share of marks']} />
                  <Bar dataKey="v" radius={[5, 5, 0, 0]}>{bloom.map((b) => <Cell key={b.k} fill={BLOOM_COLORS[b.k]} />)}</Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
          {q.lower_order_heavy.length > 0 && <p className="mt-2 text-xs text-amber-300">Over 60% lower-order marks: {q.lower_order_heavy.join(', ')}</p>}
        </Card>
        <Card title="SDGs addressed" note="UN Sustainable Development Goals the year's curriculum maps to (SAR 2025 1.6).">
          <div className="flex flex-wrap gap-1.5">
            {Array.from({ length: 17 }, (_, i) => i + 1).map((n) => (
              <span key={n} className={`flex h-9 w-9 items-center justify-center rounded-lg text-xs font-semibold ${q.sdgs.includes(n) ? 'bg-emerald-400/20 text-emerald-200' : 'bg-white/5 text-slate-600'}`}>{n}</span>
            ))}
          </div>
        </Card>
      </div>
      <Card title="Courses" note="Open a course to tag its SDGs and complex-problem attributes (WP1–WP7).">
        <div className="max-h-[22rem] overflow-y-auto pr-1">
          <table className="w-full text-sm">
            <thead><tr><th className={th}>Course</th><th className={th}>Complex problems</th><th className={th}>SDGs</th><th className={th}>K1–K2</th></tr></thead>
            <tbody>
              {q.rows.map((c) => (
                <tr key={c.id} className="cursor-pointer border-t border-white/5 hover:bg-white/5" onClick={() => onOpen(c.id)}>
                  <td className={td}>{c.name}<div className="font-mono text-[11px] text-slate-500">{c.code} · sem {c.semester}{c.unassessed_cos.length ? ` · ${c.unassessed_cos.join(', ')} not assessed` : ''}</div></td>
                  <td className={`${td} text-xs`}>{c.cep.join(' ') || <span className="text-slate-600">—</span>}</td>
                  <td className={`${td} text-xs`}>{c.sdgs.join(', ') || <span className="text-slate-600">—</span>}</td>
                  <td className={`${td} text-xs ${c.lower_order_pct > 60 ? 'text-amber-300' : ''}`}>{c.lower_order_pct === null ? '—' : `${c.lower_order_pct}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
    </div>
  );
}

// ── Course file ─────────────────────────────────────────────────────────────────
function TagPicker({ label, options, value, onChange, disabled }) {
  return (
    <div>
      <p className="mb-1 text-[11px] uppercase tracking-wider text-slate-500">{label}</p>
      <div className="flex flex-wrap gap-1.5">
        {options.map(([k, title]) => {
          const on = value.includes(k);
          return (
            <button key={k} type="button" disabled={disabled} title={title}
                    onClick={() => onChange(on ? value.filter((x) => x !== k) : [...value, k])}
                    className={`rounded-md px-2 py-1 text-[11px] ${on ? 'bg-emerald-400/20 text-emerald-200' : 'bg-white/5 text-slate-500'} ${disabled ? 'cursor-default' : 'hover:bg-white/10'}`}>{k}</button>
          );
        })}
      </div>
    </div>
  );
}

function CourseFile({ id, onBack, fw }) {
  const [c, setC] = useState(null);
  const [msg, setMsg] = useState('');
  const [sheet, setSheet] = useState({ name: '', kind: 'internal', held_on: '', file: null });
  const load = useCallback(() => api.course(id).then(setC).catch((e) => setMsg(e.message)), [id]);
  useEffect(() => { load(); }, [load]);
  if (!c) return <p className="flex items-center gap-2 text-slate-400"><Loader2 className="animate-spin" size={16} /> Loading…</p>;
  const target = c.settings.po_target;
  const strength = (co, o) => c.mapping.find((m) => m.co === co && m.outcome === o)?.strength || 0;
  const setCell = async (co, o, v) => { try { await api.saveMapping(c.id, [{ co, outcome: o, strength: Number(v) }]); load(); } catch (e) { setMsg(e.message); } };
  const doImport = async (e) => {
    e.preventDefault();
    try { setMsg((await api.importSheet(c.id, sheet)).message); setSheet({ name: '', kind: 'internal', held_on: '', file: null }); load(); } catch (err) { setMsg(err.message); }
  };
  const att = c.attainment;
  const qual = c.quality;
  const saveTags = async (data) => { try { await api.patchCourse(c.id, data); load(); } catch (e) { setMsg(e.message); } };
  return (
    <div className="space-y-5">
      <button onClick={onBack} className="flex items-center gap-1 text-xs text-slate-400 hover:text-white"><ChevronLeft size={14} /> All courses</button>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="font-mono text-xs text-cyan-300">{c.code} · Semester {c.semester} · {c.year} · {c.kind}</p>
          <h2 className="font-display text-2xl font-bold text-white">{c.name}</h2>
          <p className="text-sm text-slate-400">Course coordinator: {c.coordinator || '—'} · {c.students ?? '—'} students · {c.credits} credits</p>
        </div>
        <button className={btnGhost} onClick={() => api.coursePdf(c.id, `course-file-${c.code}-${c.year}.pdf`).catch((e) => setMsg(e.message))}><FileText size={13} className="mr-1 inline" />Course file (PDF)</button>
      </div>
      {msg && <p className="text-sm text-cyan-300">{msg}</p>}

      {fw && (
        <Card title="SAR 2025 tags" note="Which complex-engineering-problem attributes the course exercises and which UN SDGs it addresses (criteria 1.5, 1.6, 2.3). The course coordinator keeps these.">
          <div className="grid gap-4 lg:grid-cols-2">
            <TagPicker label="Complex-problem attributes" options={Object.entries(fw.wp)} value={qual.cep} disabled={!c.can_edit}
                       onChange={(v) => saveTags({ cep: v })} />
            <TagPicker label="SDGs" options={Object.entries(fw.sdg).map(([k, t]) => [Number(k), `SDG ${k} · ${t}`])} value={qual.sdgs} disabled={!c.can_edit}
                       onChange={(v) => saveTags({ sdgs: v })} />
          </div>
          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs text-slate-400">
            <span className="text-[11px] uppercase tracking-wider text-slate-500">Bloom mix of the marks</span>
            {qual.tagged_pct ? Object.entries(qual.bloom).filter(([, v]) => v).map(([k, v]) => <span key={k} className="rounded-md px-2 py-0.5" style={{ background: `${BLOOM_COLORS[k]}33`, color: BLOOM_COLORS[k] }}>{k} {v}%</span>)
              : <span>no Bloom-tagged questions yet</span>}
            {qual.lower_order_pct > 60 && <span className="text-amber-300">· {qual.lower_order_pct}% lower-order: add K3+ questions</span>}
            {qual.unassessed_cos.length > 0 && <span className="text-amber-300">· not assessed: {qual.unassessed_cos.join(', ')}</span>}
          </div>
        </Card>
      )}

      <Card title="Course outcomes and attainment" note={`CIE and SEE: share of students reaching ${c.settings.target_pct}% of a CO's marks → level (≥${c.settings.level3_pct}% = 3, ≥${c.settings.level2_pct}% = 2, ≥${c.settings.level1_pct}% = 1). Direct = ${c.settings.internal_weight * 100}% CIE + ${100 - c.settings.internal_weight * 100}% SEE; final = ${c.settings.direct_weight * 100}% direct + ${100 - c.settings.direct_weight * 100}% exit survey.`}>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead><tr><th className={th}>CO</th><th className={th}>CIE</th><th className={th}>SEE</th><th className={th}>Direct</th><th className={th}>Survey</th><th className={th}>Attained</th></tr></thead>
            <tbody>
              {att.cos.map((o) => (
                <tr key={o.code} className="border-t border-white/5 align-top">
                  <td className={`${td} max-w-md`}><span className="font-mono text-cyan-300">{o.code}</span> <span className="text-[11px] text-violet-300">{o.bloom}</span><div className="text-xs text-slate-400">{o.text}</div></td>
                  <td className={td}>{o.internal_pct ?? '—'}{o.internal_pct !== null && '%'} <span className="text-xs text-slate-500">L{o.internal_level ?? '–'}</span></td>
                  <td className={td}>{o.external_pct ?? '—'}{o.external_pct !== null && '%'} <span className="text-xs text-slate-500">L{o.external_level ?? '–'}</span></td>
                  <td className={td}>{fmt(o.direct)}</td>
                  <td className={td}>{o.survey_mean ? `${o.survey_mean}/5` : '—'}</td>
                  <td className={`${td} font-semibold ${lvlCls(o.attainment, target)}`}>{fmt(o.attainment)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <Card title="CO – PO / PSO mapping" note="1 low, 2 medium, 3 high. The bottom row is this course's attainment of each PO / PSO.">
        <div className="overflow-x-auto">
          <table className="text-sm">
            <thead><tr><th className={th}>CO</th>{c.outcomes.map((o) => <th key={o.code} className={`${th} text-center`} title={o.title}>{o.code}</th>)}</tr></thead>
            <tbody>
              {att.cos.map((o) => (
                <tr key={o.code} className="border-t border-white/5">
                  <td className={`${td} font-mono text-cyan-300`}>{o.code}</td>
                  {c.outcomes.map((p) => {
                    const v = strength(o.code, p.code);
                    return (
                      <td key={p.code} className="px-1 py-1 text-center">
                        {c.can_edit ? (
                          <select value={v} onChange={(e) => setCell(o.code, p.code, e.target.value)}
                                  className={`w-10 rounded bg-white/5 px-1 py-0.5 text-center text-xs ${v ? 'text-white' : 'text-slate-600'}`}>
                            {[0, 1, 2, 3].map((n) => <option key={n} value={n}>{n || '·'}</option>)}
                          </select>
                        ) : <span className={v ? 'text-white' : 'text-slate-600'}>{v || '·'}</span>}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr className="border-t border-white/20">
                <td className={`${td} text-xs text-slate-400`}>Attained</td>
                {c.outcomes.map((p) => <td key={p.code} className={`px-1 py-2 text-center text-xs ${lvlCls(att.po[p.code], target)}`}>{att.po[p.code] !== undefined ? fmt(att.po[p.code]) : '·'}</td>)}
              </tr>
            </tbody>
          </table>
        </div>
      </Card>

      {att.cos.length === 0 ? (
        <Card title="Set-up pending" note="This course has no COs yet. CampusSphere has drafted them: the course coordinator approves the draft under Approvals (or it applies itself after the review window).">{null}</Card>
      ) : <QuestionPapers course={c} cos={att.cos} onChange={load} />}

      <Card title="Assessments" note="Imported marks sheets. Only each question's totals are kept: CampusSphere stores no student's marks. The template's optional Bloom row (K1–K6) tags each question's level."
            right={<button className={btnGhost} onClick={() => api.template(c.id, `${c.code}-${c.year}-marks-template.xlsx`)}><Download size={13} className="mr-1 inline" />Marks sheet template</button>}>
        <div className="space-y-3">
          {c.assessments.length === 0 && <p className="text-sm text-slate-400">No assessments imported yet.</p>}
          {c.assessments.map((a) => (
            <div key={a.id} className="rounded-xl bg-white/5 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="text-slate-200"><span className="font-semibold">{a.name}</span> <span className="text-xs text-slate-500">{a.kind === 'external' ? 'SEE' : 'CIE'} · {a.held_on || ''} · {a.students} students</span></span>
                {c.can_edit && <button onClick={() => api.removeAssessment(a.id).then(load)} className="rounded p-1 text-slate-500 hover:text-rose-300"><Trash2 size={14} /></button>}
              </div>
              <div className="mt-2 flex flex-wrap gap-1.5">
                {a.questions.map((q) => (
                  <span key={q.label} className="rounded-md bg-white/5 px-2 py-1 text-[11px] text-slate-300" title={`Average ${q.mean}/${q.max}`}>
                    {q.label} · <span className="text-cyan-300">{q.co}</span>{q.bloom && <span className="text-violet-300"> · {q.bloom}</span>} · {q.attempted ? Math.round((100 * q.reached) / q.attempted) : 0}% reached
                  </span>
                ))}
              </div>
            </div>
          ))}
          {c.can_edit && (
            <form onSubmit={doImport} className="grid gap-2 rounded-xl border border-white/10 p-3 sm:grid-cols-4">
              <input className={inputCls} required value={sheet.name} onChange={(e) => setSheet((s) => ({ ...s, name: e.target.value }))} placeholder="CIE-1 / SEE / Assignment 2" />
              <select className={inputCls} value={sheet.kind} onChange={(e) => setSheet((s) => ({ ...s, kind: e.target.value }))}><option value="internal">Internal (CIE)</option><option value="external">End-semester (SEE)</option></select>
              <input type="date" className={inputCls} value={sheet.held_on} onChange={(e) => setSheet((s) => ({ ...s, held_on: e.target.value }))} />
              <input type="file" required accept=".xlsx,.csv" className="text-xs text-slate-300" onChange={(e) => setSheet((s) => ({ ...s, file: e.target.files[0] || null }))} />
              <div className="sm:col-span-4"><button className={btnPrimary}><Upload size={13} className="mr-1 inline" />Import marks sheet</button></div>
            </form>
          )}
        </div>
      </Card>
    </div>
  );
}

function Courses({ prog, years, onOpen }) {
  const [year, setYear] = useState(years[0]);
  const [rows, setRows] = useState(null);
  useEffect(() => { if (year) { setRows(null); api.courses(prog, year).then(setRows); } }, [prog, year]);
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2">{years.map((y) => <button key={y} onClick={() => setYear(y)} className={`rounded-full px-3 py-1 text-xs ${y === year ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{y}</button>)}</div>
      {!rows ? <p className="flex items-center gap-2 text-slate-400"><Loader2 className="animate-spin" size={16} /> Loading…</p> : (
        <Card title={`Course files · ${year}`} note={`${rows.length} courses. Course coordinators keep their own course's COs, mapping and marks.`}>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr><th className={th}>Course</th><th className={th}>Sem</th><th className={th}>Coordinator</th><th className={th}>COs</th><th className={th}>Assessments</th><th className={th}>CO avg</th></tr></thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.id} className="cursor-pointer border-t border-white/5 hover:bg-white/5" onClick={() => onOpen(c.id)}>
                    <td className={td}>{c.name}<div className="font-mono text-[11px] text-slate-500">{c.code} · {c.kind}</div></td>
                    <td className={td}>{c.semester}</td><td className={td}>{c.coordinator || '—'}</td><td className={td}>{c.cos}</td>
                    <td className={td}>{c.assessments}</td><td className={`${td} ${lvlCls(c.attainment)}`}>{fmt(c.attainment)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
    </div>
  );
}

function OutcomeList({ prog, canManage }) {
  const [rows, setRows] = useState([]);
  const [edit, setEdit] = useState(null);
  const [msg, setMsg] = useState('');
  const load = () => api.outcomes(prog).then(setRows);
  useEffect(() => { load(); }, [prog]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => { try { setMsg((await api.saveOutcome({ programme: prog, ...edit })).message); setEdit(null); load(); } catch (e) { setMsg(e.message); } };
  return (
    <div className="grid gap-5 lg:grid-cols-3">
      {['PEO', 'PO', 'PSO'].map((k) => (
        <Card key={k} title={{ PEO: 'Programme Educational Objectives', PO: 'Programme Outcomes', PSO: 'Programme Specific Outcomes' }[k]}>
          <ul className="space-y-2.5 text-sm">
            {rows.filter((r) => r.kind === k).map((r) => (
              <li key={r.code} className={canManage ? 'cursor-pointer rounded-lg p-1 hover:bg-white/5' : ''} onClick={() => canManage && setEdit({ kind: r.kind, code: r.code, title: r.title || '', text: r.text })}>
                <span className="font-mono text-cyan-300">{r.code}</span>{r.title && <span className="ml-1 font-semibold text-slate-200">{r.title}</span>}
                <p className="text-xs text-slate-400">{r.text}</p>
              </li>
            ))}
          </ul>
        </Card>
      ))}
      {edit && (
        <div className="glass space-y-2 rounded-2xl p-5 lg:col-span-3">
          <p className={labelCls}>Edit {edit.code}</p>
          <input className={inputCls} value={edit.title} onChange={(e) => setEdit((s) => ({ ...s, title: e.target.value }))} placeholder="Short title" />
          <textarea rows={3} className={inputCls} value={edit.text} onChange={(e) => setEdit((s) => ({ ...s, text: e.target.value }))} />
          <div className="flex gap-2"><button className={btnPrimary} onClick={save}>Save</button><button className={btnGhost} onClick={() => setEdit(null)}>Cancel</button>{msg && <span className="text-sm text-cyan-300">{msg}</span>}</div>
        </div>
      )}
    </div>
  );
}

export default function Outcomes() {
  const [prog, setProg] = useState('IT');
  const [access, setAccess] = useState(null);
  const [years, setYears] = useState([]);
  const [tab, setTab] = useState('attainment');
  const [course, setCourse] = useState(null);
  const [fw, setFw] = useState(null);
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const loadFw = useCallback(() => api.framework(prog).then(setFw).catch(() => setFw(null)), [prog]);
  useEffect(() => {
    api.access(prog).then((a) => {
      setAccess(a);
      if (!a.manage && a.my_courses?.length) setTab((t) => (t === 'attainment' ? 'approvals' : t));     // coordinators land on their approvals
      if (!a.view && a.coe) setTab('exam');
    }).catch(() => setAccess({ view: false }));
    api.years(prog).then((y) => setYears(y.years)).catch(() => {});
  }, [prog]);
  useEffect(() => { loadFw(); }, [loadFw]);
  const adopt = async () => {
    if (!window.confirm(`Move ${prog} to the 11 POs of NBA SAR 2025? Old PO6 and PO7 become PO6 "The engineer and the world"; PO8–PO12 move up one. Every CO mapping is re-pointed (the stronger strength is kept where two meet).`)) return;
    setBusy(true);
    try { setNote((await api.adopt2025(prog)).message); loadFw(); setTab('outcomes'); } catch (e) { setNote(e.message); } finally { setBusy(false); }
  };
  if (!access) return null;
  if (!access.view && access.coe) {
    return (
      <PageTransition className="mx-auto min-h-screen max-w-7xl space-y-5 px-4 pb-20 pt-28 sm:px-6">
        <DashboardHeading eyebrow="Outcome-based education" title="Exam Cell: marks for every course" />
        <select className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-sm text-white" value={prog} onChange={(e) => setProg(e.target.value)}>
          <option value="IT">IT</option><option value="CIVIL">Civil</option>
        </select>
        <ExamCell prog={prog} />
      </PageTransition>
    );
  }
  if (!access.view) return <PageTransition className="mx-auto max-w-5xl px-4 pt-28 text-slate-400">The IQAC, NBA coordinators, HODs, course coordinators and management can see outcome attainment.</PageTransition>;
  return (
    <PageTransition className="mx-auto min-h-screen max-w-7xl space-y-5 px-4 pb-20 pt-28 sm:px-6">
      <DashboardHeading eyebrow="Outcome-based education" title={`${prog}: outcomes and attainment`} />
      <div className="flex flex-wrap items-center gap-2">
        <select className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-sm text-white" value={prog} onChange={(e) => { setProg(e.target.value); setCourse(null); }}>
          <option value="IT">IT</option><option value="CIVIL">Civil</option>
        </select>
        {[['approvals', 'Approvals'], ['attainment', 'PO attainment'], ['quality', 'SAR 2025 coverage'], ['courses', 'Course files'], ['outcomes', 'PEOs, POs, PSOs'],
          ...((access.manage || access.coe || access.iqac) ? [['exam', 'Exam Cell']] : []), ['automation', 'Automation']].map(([k, l]) => (
          <button key={k} onClick={() => { setTab(k); setCourse(null); }} className={`rounded-full px-4 py-1.5 text-sm ${tab === k && !course ? 'bg-cyan-400/20 text-cyan-200' : 'bg-white/5 text-slate-400'}`}>{l}</button>
        ))}
        {fw && <span className={`ml-auto rounded-full px-3 py-1 text-xs ${fw.set === 'gapc4' ? 'bg-emerald-400/15 text-emerald-200' : 'bg-amber-400/15 text-amber-200'}`}>{fw.label}</span>}
      </div>
      {fw?.can_adopt && (
        <div className="glass flex flex-wrap items-center gap-3 rounded-2xl border border-amber-400/30 p-4 text-sm">
          <Sparkles size={16} className="text-amber-300" />
          <p className="flex-1 text-slate-300">{prog} still uses the 12 POs of the older SAR. NBA's SAR 2025 uses the 11 POs of GAPC v4.0.</p>
          {access.manage && <button className={btnPrimary} disabled={busy} onClick={adopt}>{busy ? 'Moving…' : 'Move to the 11 POs'}</button>}
        </div>
      )}
      {note && <p className="text-sm text-cyan-300">{note}</p>}
      {tab === 'approvals' && !course ? <Approvals prog={prog} fw={fw} canManage={access.manage} />
        : tab === 'exam' && !course ? <ExamCell prog={prog} />
        : tab === 'automation' && !course ? <Automation />
        : years.length === 0 && tab !== 'outcomes' ? <p className="text-sm text-slate-400">No course offerings recorded for {prog} yet.</p>
        : course ? <CourseFile id={course} onBack={() => setCourse(null)} fw={fw} />
        : tab === 'attainment' ? <Attainment prog={prog} years={years} onOpenCourse={setCourse} canManage={access.manage} />
        : tab === 'quality' ? <Quality prog={prog} years={years} onOpen={setCourse} />
        : tab === 'courses' ? <Courses prog={prog} years={years} onOpen={setCourse} />
        : <OutcomeList prog={prog} canManage={access.manage} />}
    </PageTransition>
  );
}
