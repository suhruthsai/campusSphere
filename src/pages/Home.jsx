// Home.jsx — the MVSR digital twin, with a directory of the real campus buildings below it
// (from the database, grouped by type). Clicking a building flies the 3D camera to it.
// This is also the front door for guests (not signed in): the same campus, with Mitra open and public
// information only (the API hides staff names from guests; the Route finder needs an account).
import { ChevronRight } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { useAuth } from '../context/AuthContext.jsx';
import SuhruthDigitalTwin from '../components/three/SuhruthDigitalTwin.jsx';
import GuidePanel from '../components/GuidePanel.jsx';
import PageTransition from '../components/PageTransition.jsx';
import LinkButton from '../components/ui/LinkButton.jsx';
import { buildingsApi, classroomsApi, timetableApi } from '../utils/api.js';
import { istNow, liveSessionsByBuilding } from '../components/three/twinExtras.js';
import { useCampusStore } from '../store/useCampusStore.js';

export default function Home() {
  const { user } = useAuth();
  const openMitra = Boolean(useLocation().state?.openMitra);   // "Ask Mitra" on the Morning Brief
  // Guests on a big screen meet Mitra open; on a phone she starts as the small button so the campus stays in view
  const [wide] = useState(() => typeof window !== 'undefined' && window.matchMedia('(min-width: 768px)').matches);
  const [buildings, setBuildings] = useState([]);
  const [live, setLive] = useState({});
  const [selected, setSelected] = useState(null);

  const [failed, setFailed] = useState(false);
  const groups = useMemo(() => groupBuildings(buildings), [buildings]);
  const busy = buildings.filter((b) => live[b.id]?.length).length;

  useEffect(() => {
    buildingsApi.list().then(setBuildings).catch(() => { setBuildings([]); setFailed(true); });
    Promise.all([timetableApi.list(), classroomsApi.list()])
      .then(([entries, rooms]) => setLive(liveSessionsByBuilding(entries, rooms, istNow())))
      .catch(() => setLive({}));
  }, []);

  const flyTo = (b) => {
    setSelected(b.id);
    useCampusStore.getState().setAIFlyTarget(b.id);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <PageTransition className="relative min-h-screen">
      {/* ── Full 3D Digital Twin Hero Section ──────────────────────────────── */}
      <section className="keep-dark pt-[76px] px-4 sm:px-6" style={{ color: 'inherit' }}>
        <SuhruthDigitalTwin />
      </section>
      <GuidePanel defaultOpen={openMitra || (!user && wide)} />

      {/* ── Building directory, grouped like a campus map legend ───────────── */}
      <section className="px-4 pb-20 pt-8 sm:px-6">
        <div className="mx-auto max-w-7xl">
          <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
            <div>
              <h2 className="font-display text-xl font-bold" style={{ color: 'var(--text)' }}>Buildings</h2>
              <p className="mt-1 text-sm" style={{ color: 'var(--text-2)' }}>
                Select one to see it on the 3D map
                {buildings.length > 0 && (
                  <span style={{ color: 'var(--text-3)' }}>
                    {' · '}{buildings.length} buildings{busy > 0 && ` · ${busy} with classes now`}
                  </span>
                )}
              </p>
            </div>
            {user && (
              <LinkButton to="/navigation" variant="ghost" size="sm">
                Route finder <ChevronRight size={14} />
              </LinkButton>
            )}
          </div>

          {failed ? (
            <p className="text-sm" style={{ color: 'var(--text-3)' }}>Building list unavailable right now.</p>
          ) : (
            <div className="grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
              {groups.map((g) => (
                <div key={g.label}>
                  <h3 className="flex items-baseline justify-between border-b pb-2 text-[11px] font-semibold uppercase tracking-[0.08em]"
                    style={{ borderColor: 'var(--border)', color: 'var(--text-3)' }}>
                    {g.label}<span className="tabular-nums">{g.items.length}</span>
                  </h3>
                  <ul className="mt-1">
                    {g.items.map((b) => (
                      <li key={b.id}>
                        <BuildingRow building={b} classesNow={live[b.id]?.length || 0}
                          active={selected === b.id} onClick={() => flyTo(b)} />
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>
    </PageTransition>
  );
}

// Building types (from the database) → the directory column they sit in. Unknown types fall into "Other".
const GROUPS = [
  { label: 'Academic & Research', types: ['academic', 'research & development', 'research'] },
  { label: 'Labs & Library', types: ['lab', 'library'] },
  { label: 'Administration', types: ['admin', 'administration'] },
  { label: 'Hostels & Amenities', types: ['hostel', 'canteen', 'sports'] },
];

function groupBuildings(list) {
  const out = GROUPS.map((g) => ({ label: g.label, items: [] }));
  const other = { label: 'Other', items: [] };
  for (const b of list) {
    const t = String(b.type || '').trim().toLowerCase();
    const i = GROUPS.findIndex((g) => g.types.includes(t));
    (i >= 0 ? out[i] : other).items.push(b);
    // A building that houses admin offices (the Civil & IT Block has the Admin Office) also shows under Administration
    const admin = GROUPS.findIndex((g) => g.label === 'Administration');
    if (i !== admin && (b.departments || []).some((d) => /admin office/i.test(d))) {
      const offices = (b.departments || []).filter((d) => /admin office|principal|accounts/i.test(d));
      out[admin].items.push({ ...b, note: offices.join(' · ') });
    }
  }
  const byName = (a, b) => a.name.localeCompare(b.name, 'en', { numeric: true });
  return [...out, other].filter((g) => g.items.length).map((g) => ({ ...g, items: g.items.sort(byName) }));
}

function BuildingRow({ building, classesNow, active, onClick }) {
  const color = building.color || 'var(--brand-solid)';
  const { note } = building;
  const floors = Number(building.floors) || 0;
  return (
    <button type="button" onClick={onClick} aria-pressed={active}
      className="group flex w-full items-center gap-3 rounded-r-md py-2.5 pl-3 pr-2 text-left transition-colors hover:bg-[var(--surface-hover)]"
      style={{
        background: active ? `color-mix(in srgb, ${color} 12%, transparent)` : undefined,
        boxShadow: `inset ${active ? 4 : 2}px 0 0 ${color}`,
      }}>
      <span className="min-w-0 flex-1">
        <span className="block text-sm font-semibold leading-snug" style={{ color: 'var(--text)' }}>{building.name}</span>
        {note && <span className="block text-xs" style={{ color: 'var(--text-3)' }}>{note}</span>}
        {classesNow > 0 && (
          <span className="block text-xs" style={{ color: 'var(--text-2)' }}>
            {classesNow} class{classesNow === 1 ? '' : 'es'} now
          </span>
        )}
      </span>
      {floors > 0 && (
        <span className="shrink-0 text-xs tabular-nums" style={{ color: 'var(--text-3)' }}>
          {floors} {floors === 1 ? 'floor' : 'floors'}
        </span>
      )}
    </button>
  );
}
