// mechEeeRooms — the rooms of the Mech & EEE Block, used by the twin's "Floor Plan Layout" cards and by the
// room interiors (MechEEEBlock3DModal). Sources: MVSR's campus video (youtube.com/watch?v=8ClKorz_6jg,
// 12:50–17:45) and the college website's Mechanical and EEE laboratory pages. Room codes are used only where the
// video shows them on a door (MC-4, MEG03B, M-12A); which floor each room is on is approximate.

export const FLOORS = ['Ground floor', 'First floor', 'Second floor'];
export const DEPTS = {
  mech: { label: 'Mechanical', color: '#F59E0B', hex: 0xf59e0b },
  eee: { label: 'EEE', color: '#3B82F6', hex: 0x3b82f6 },
  common: { label: 'Shared', color: '#94A3B8', hex: 0x94a3b8 },
};
export const W = 'website', V = 'video';

// area: m² (from the website where marked; otherwise a size that fits what the video shows)
export const ROOMS = [
  // ── Ground floor: offices and the heavy labs ─────────────────────────────
  { id: 'mech-office', name: 'Mechanical Department Office', dept: 'mech', floor: 0, kind: 'office', area: 75,
    facts: [[V, 'Meeting table, file cabinets and the department photo wall']] },
  { id: 'heat', name: 'Heat Power Laboratory', dept: 'mech', floor: 0, kind: 'heatpower', area: 400,
    facts: [[W, '400 m²'], [W, 'Computer-controlled diesel engine and an oil-fired steam boiler'], [V, 'Engine test rigs, a large boiler tank, glass cabins and wooden benches; roller-shutter entrance']] },
  { id: 'hms', name: 'Hydraulic Machines Laboratory', dept: 'mech', floor: 0, kind: 'hydraulics', area: 338,
    facts: [[W, '338 m²'], [W, 'Kaplan, Pelton and Francis turbines'], [V, 'Turbine and pump test rigs']] },
  { id: 'mcmt', name: 'Metal Cutting & Machine Tools Lab', dept: 'mech', floor: 0, kind: 'machineshop', area: 350,
    facts: [[W, '350 m²'], [V, 'Lathes, milling and drilling machines with yellow safety lanes on the floor']] },
  { id: 'workshop', name: 'Workshop Practice', dept: 'mech', floor: 0, kind: 'workshop', area: 420,
    facts: [[W, '420 m²'], [W, 'Carpentry, fitting, plumbing, sheet metal, house wiring and welding']] },
  { id: 'auto', name: 'Automobile Engineering Lab', dept: 'mech', floor: 0, kind: 'auto', area: 440,
    facts: [[W, '440 m²'], [W, 'A complete truck chassis; ignition, injection and hydraulic-brake assemblies'], [V, 'The block’s signboard lists Automobile Engineering alongside Mechanical and EEE']] },
  { id: 'eee-office', code: 'MEG03B', name: 'EEE Department Office', dept: 'eee', floor: 0, kind: 'office', area: 60,
    facts: [[V, 'Room MEG03B (door sign)'], [W, 'EEE was established in 1997; B.E. (EEE), NBA-accredited from 15 June 2022']] },
  { id: 'em', name: 'Electrical Machines Laboratory', dept: 'eee', floor: 0, kind: 'emlab', area: 220,
    facts: [[W, '14 AC and 15 DC machines, transformers and 321 measuring instruments'], [V, 'Motor–generator sets on benches with brake-test dynamometers']] },
  { id: 'wash-b0', name: 'Boys Washroom', dept: 'common', floor: 0, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },
  { id: 'wash-g0', name: 'Girls Washroom', dept: 'common', floor: 0, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },

  // ── First floor: design and manufacturing labs, Mechanical teaching ──────
  { id: 'cad', code: 'MC-4', name: 'Mech CAD Centre', dept: 'mech', floor: 1, kind: 'cad', area: 180,
    facts: [[V, 'Room MC-4, signed “Mech – CAD Center”'], [W, '180 m²; 75 systems with AutoCAD, SolidWorks, CATIA and ANSYS'], [V, 'Rows of computers with red chairs']] },
  { id: 'fms', name: 'Robotics & CNC (Flexible Manufacturing)', dept: 'mech', floor: 1, kind: 'robotics', area: 110,
    facts: [[W, 'Flexible manufacturing system: a CNC lathe, CNC milling machines and a robot arm'], [V, 'Yellow robot arm and a red MTAB CNC trainer']] },
  { id: 'mms', name: 'Metallurgy & Material Science Lab', dept: 'mech', floor: 1, kind: 'metallurgy', area: 110,
    facts: [[W, '110 m²; 18 metallurgical microscopes'], [V, 'Microscope benches and blue cabinets']] },
  { id: 'mi', name: 'Metrology & Instrumentation Lab', dept: 'mech', floor: 1, kind: 'metrology', area: 80,
    facts: [[W, '80 m²']] },
  { id: 'mp', name: 'Manufacturing Processes Lab', dept: 'mech', floor: 1, kind: 'testing', area: 200,
    facts: [[W, '200 m²'], [V, 'Testing machine and presses']] },
  { id: 'dom', name: 'Dynamics of Machines Lab', dept: 'mech', floor: 1, kind: 'dynamics', area: 100,
    facts: [[V, 'Gyroscope and governor apparatus']] },
  { id: 'mech-staff', name: 'Mechanical Staff Room', dept: 'mech', floor: 1, kind: 'staffroom', area: 90,
    facts: [[V, 'Partitioned faculty cubicles']] },
  { id: 'mclass-1', name: 'Smart Classroom', dept: 'mech', floor: 1, kind: 'classroom', area: 80,
    facts: [[V, 'Smart board, red-topped desks, blue-and-peach accent wall'], [V, 'Classrooms are highly ventilated (campus video caption)']] },
  { id: 'mclass-2', name: 'Classroom', dept: 'mech', floor: 1, kind: 'classroom', area: 75,
    facts: [[V, 'Whiteboard, curtained windows and ceiling fans']] },
  { id: 'seminar', name: 'Seminar Hall', dept: 'common', floor: 1, kind: 'seminar', area: 160,
    facts: [[V, 'Tiered seating with red and blue chairs, steel railings and a projector screen']] },
  { id: 'wash-b1', name: 'Boys Washroom', dept: 'common', floor: 1, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },
  { id: 'wash-g1', name: 'Girls Washroom', dept: 'common', floor: 1, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },

  // ── Second floor: EEE labs and teaching ───────────────────────────────────
  { id: 'pe', name: 'Power Electronics & Microprocessors Lab', dept: 'eee', floor: 2, kind: 'kits', area: 120,
    facts: [[W, '69 power electronics kits and 16 oscilloscopes'], [V, 'Trainer kits on benches']] },
  { id: 'cm', name: 'Circuits & Measurements Lab', dept: 'eee', floor: 2, kind: 'benches', area: 110,
    facts: [[V, 'Workbenches with meter panels']] },
  { id: 'cs', name: 'Control Systems & IC Lab', dept: 'eee', floor: 2, kind: 'kits', area: 100,
    facts: [[W, '7 digital IC trainers, 9 linear IC trainers and a 20 MHz storage oscilloscope']] },
  { id: 'ps', name: 'Power Systems Lab', dept: 'eee', floor: 2, kind: 'powersys', area: 140,
    facts: [[W, 'Alternators and two transmission-line models'], [V, 'Large patch-wire training panel']] },
  { id: 'sim', name: 'Simulation Lab', dept: 'eee', floor: 2, kind: 'computers', area: 110,
    facts: [[W, '25 Core i3 and 43 Pentium IV computers, with UPS backup']] },
  { id: 'dsp', name: 'Digital Signal Processing Lab', dept: 'eee', floor: 2, kind: 'computers', area: 90,
    facts: [[W, '25 Core i3 computers and 11 DSP processor kits']] },
  { id: 'rnd', name: 'EEE Research & Development Lab', dept: 'eee', floor: 2, kind: 'benches', area: 70,
    facts: [[W, '3 kW rooftop solar PV hybrid system: ten 330 Wp modules and a 5 kVA hybrid inverter']] },
  { id: 'exam', code: 'M-12A', name: 'Examination Cell · Confidential Section', dept: 'common', floor: 2, kind: 'examcell', area: 45,
    facts: [[V, 'Room M-12A, signed “Examination Cell” and “Confidential Section”']] },
  { id: 'eee-cabins', name: 'EEE Faculty Cabins', dept: 'eee', floor: 2, kind: 'cabins', area: 85,
    facts: [[V, 'Curtained cabins with faculty nameplates']] },
  { id: 'eclass', name: 'Smart Classroom', dept: 'eee', floor: 2, kind: 'classroom', area: 80,
    facts: [[V, 'Red-topped desks and a blue-and-peach accent wall']] },
  { id: 'common-room', name: 'Girls’ Common Room', dept: 'common', floor: 2, kind: 'commonroom', area: 40,
    facts: [[V, 'Seating room for students between classes']] },
  { id: 'wash-b2', name: 'Boys Washroom', dept: 'common', floor: 2, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },
  { id: 'wash-g2', name: 'Girls Washroom', dept: 'common', floor: 2, kind: 'washroom', area: 40, facts: [[V, 'White-tiled, with a wood-finish band; basins and cubicles']] },
];

// Card type for the twin's floor-plan grid (same types the other blocks use)
const CARD = { office: 'hod', staffroom: 'cabin', cabins: 'cabin', examcell: 'cabin', commonroom: 'cabin',
  classroom: 'class', seminar: 'seminar', washroom: 'washroom' };

/** layoutData in the twin's format: one entry per floor, each room a card whose 3D View opens its interior. */
export function mechEeeLayout() {
  return ['Ground Floor', 'First Floor', 'Second Floor'].map((floor, i) => ({
    floor,
    rooms: ROOMS.filter((r) => r.floor === i).map((r) => ({
      type: CARD[r.kind] || 'lab',
      label: r.code ? `${r.name} (${r.code})` : r.name,
      id: r.code || r.id,
      mechRoom: r.id,                       // opens this room's interior instead of the classroom walkthrough
    })),
  }));
}

export const mechEeeStats = () => ({
  floors: 3,
  classes: ROOMS.filter((r) => r.kind === 'classroom').length,
  labs: ROOMS.filter((r) => !CARD[r.kind]).length,
  staffCabins: ROOMS.filter((r) => ['office', 'staffroom', 'cabins', 'examcell'].includes(r.kind)).length,
  washrooms: ROOMS.filter((r) => r.kind === 'washroom').length,
  layoutData: mechEeeLayout(),
});
