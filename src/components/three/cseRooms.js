// cseRooms — the rooms of the CSE Block, for the twin's "Floor Plan Layout" cards and the 3D room views
// (BlockRooms3DModal).
// Sources:
//  - The CSE lab page (mvsrec.edu.in article 709) and mvsrec.in: CSE has 9 labs. Labs 8 and 9 are in the S&H block
//    (1st and 2nd floor there), so 7 are in this block: Lab-1 to Lab-4 at 128 m² and Lab-5 to Lab-7 at 62 m², with
//    their systems and the classes held in each. Labs 1–4 are on the ground floor and the three small labs (5–7)
//    on the first floor: the first floor has only three labs.
//  - The college's infrastructure list (article 655): classroom and tutorial-room codes and areas. Codes are
//    CS + floor letter (G ground, F first, S second), as the door signs in the campus video confirm (CSG10A "Cabin
//    for Head of Dept", CSS014 "Toilet"). The building also houses IT and the Placement Cell, so its CS-coded lab
//    rows include IT labs: CSE labs are taken from the CSE lab page instead, without room codes.
//  - MVSR's campus video (youtube.com/watch?v=8ClKorz_6jg, 17:46–20:15): the look of the labs, classrooms, cabins
//    and seminar hall.
import { W, V, I } from './blockRooms.js';

const lab = (n, floor, area, name, style, systems, facts = []) => ({
  id: `cse-lab-${n}`, name: `Lab-${n} · ${name}`, dept: 'cse', floor, kind: 'complab', style, systems, area,
  facts: [[W, `Lab-${n}, ${area} m²`], ...facts],
});
const classroom = (code, floor, area) => ({
  id: code.toLowerCase(), code, name: area > 100 ? 'Large Classroom' : 'Classroom', dept: 'cse', floor, kind: 'classroom', area,
  facts: [[I, `Room ${code}, ${area} m²`], [V, 'Smart board, red-topped desks and a blue accent wall']],
});
const tutorial = (code, floor, area) => ({
  id: code.toLowerCase(), code, name: 'Tutorial Room', dept: 'cse', floor, kind: 'tutorial', area,
  facts: [[I, `Room ${code}, ${area} m²`]],
});

const ROOMS = [
  // ── Ground floor ─────────────────────────────────────────────────────────
  { id: 'cse-hod', code: 'CSG10A', name: 'Head of Department Cabin', dept: 'cse', floor: 0, kind: 'hod', area: 24,
    facts: [[V, 'Door sign “CSG10A · Cabin for Head of Dept”'], [W, 'CSE was established in 1985; NBA-accredited from 15 June 2022']] },
  { id: 'cse-office', name: 'CSE Department Office', dept: 'cse', floor: 0, kind: 'office', area: 45,
    facts: [[V, 'Office with a printer and file cabinets near the HOD’s cabin']] },
  { id: 'cse-meeting', name: 'Department Meeting Room', dept: 'cse', floor: 0, kind: 'meeting', area: 35,
    facts: [[V, 'Meeting table with red chairs']] },
  // The four ground-floor labs as filmed in the campus video (18:40–19:35), seen from inside. Lab-2 is the one
  // whose door reads "CSG02A LABORATORY"; the others follow the order the video shows them in.
  { ...lab(1, 0, 128, 'Advanced Programming (Java & Python)', 'pods', 75,
    [[W, '75 systems (HP and Lenovo Core i3), a projector and a 10 kVA UPS; batches of 66'],
     [V, 'White workstations with tall white partition columns, grey chairs, a dark-wood coffered ceiling, a ceiling projector and three slate boards']]), kind: 'cselab' },
  { ...lab(2, 0, 128, 'Data Structures & Computer Networks', 'aqua', 38,
    [[V, 'Door sign “CSG02A LABORATORY”, glass door'], [W, 'About 38 HP Core i3 systems; DSA and Computer Networks lab classes, batches of 36'],
     [V, 'White desks with low aqua partitions, black office chairs, two roll-down screens and split ACs on a white false ceiling']]), kind: 'cselab', code: 'CSG02A' },
  { ...lab(3, 0, 128, 'Software Engineering & DBMS', 'woodrows', 37,
    [[W, '37 HP Core i3 systems; SE and DBMS lab classes, batches of 36'],
     [V, 'Wood-laminate desks with raised front panels, padded royal-blue chairs, ceiling fans, grilled windows with blinds and a wall network rack']]), kind: 'cselab' },
  { ...lab(4, 0, 128, 'Operating Systems & Compiler Design', 'green', 40,
    [[W, 'About 40 systems; OS and Compiler Design lab classes, batches of 36'],
     [V, 'Long benches with pale lime-green tops, grey chairs, two roll-down screens and charts on the side wall']]), kind: 'cselab' },
  tutorial('CSG06', 0, 40),
  classroom('CSG09', 0, 72), classroom('CSG11', 0, 72), classroom('CSG12', 0, 72), classroom('CSG13', 0, 72),
  { id: 'cse-wash-b0', name: 'Boys Washroom', dept: 'common', floor: 0, kind: 'washroom', area: 30, facts: [] },
  { id: 'cse-wash-g0', name: 'Girls Washroom', dept: 'common', floor: 0, kind: 'washroom', area: 30, facts: [] },

  // ── First floor ──────────────────────────────────────────────────────────
  { ...lab(5, 1, 62, 'Server & Research Laboratory', null, 0,
    [[W, 'HP, IBM AIX and Sun Solaris servers, a Dell workstation and about 36 Core i3 PCs']]), kind: 'server' },
  { ...lab(6, 1, 62, 'Microprocessor Laboratory', null, 0,
    [[W, '8085, 8086 and 8051 trainer kits, ARM and Arduino boards, 27 PCs and CROs']]), kind: 'kits' },
  lab(7, 1, 62, 'Data Structures, DSR & Algorithms', 'whiteblue', 36,
    [[W, '36 systems; DS, DSR and DAA lab classes, batches of 36']]),
  tutorial('CSF13', 1, 40),
  classroom('CSF17', 1, 72), classroom('CSF18', 1, 72), classroom('CSF19', 1, 72),
  { id: 'cse-cabins', name: 'CSE Faculty Cabins', dept: 'cse', floor: 1, kind: 'cabins', area: 85,
    facts: [[V, 'Cabins with faculty nameplates']] },
  { id: 'cse-wash-b1', name: 'Boys Washroom', dept: 'common', floor: 1, kind: 'washroom', area: 30, facts: [] },
  { id: 'cse-wash-g1', name: 'Girls Washroom', dept: 'common', floor: 1, kind: 'washroom', area: 30, facts: [] },

  // ── Second floor ─────────────────────────────────────────────────────────
  tutorial('CSS08', 2, 50),
  { id: 'css012', code: 'CSS012', name: 'CSE Seminar Hall', dept: 'cse', floor: 2, kind: 'seminar', flat: true, area: 150,
    facts: [[V, 'Door signs “CSE SEMINAR HALL” and “CSS012 · Seminar Hall”'], [V, 'Red chairs, wood-panelled walls, a stage with a podium and a projector screen']] },
  classroom('CSS01', 2, 70), classroom('CSS03', 2, 72), classroom('CSS04', 2, 72), classroom('CSS05', 2, 72),
  classroom('CSS07', 2, 142), classroom('CSS09', 2, 72), classroom('CSS10', 2, 72), classroom('CSS11', 2, 72),
  { id: 'css014', code: 'CSS014', name: 'Toilet', dept: 'common', floor: 2, kind: 'washroom', area: 20,
    facts: [[V, 'Door sign “CSS014 · Toilet”, beside the ladies’ washroom and the staff ladies’ toilet']] },
  { id: 'cse-wash-g2', name: 'Ladies Washroom', dept: 'common', floor: 2, kind: 'washroom', area: 30,
    facts: [[V, 'Signed “Ladies Wash Room”']] },
];

export const CSE = {
  id: 'cse',
  name: 'CSE Block',
  blurb: 'Computer Science & Engineering (since 1985): B.E. CSE (240 seats), CSE (AI & ML), CSE (Data Science), CSE (IoT, Cyber Security & Blockchain) and CSIT (60 each), and M.Tech CSE (18). 7 labs here (Lab-1 to Lab-4 on the ground floor, Lab-5 to Lab-7 on the first; Labs 8 and 9 are in the S&H block), 15 classrooms and 3 tutorial rooms.',
  note: 'Labs are from the CSE lab page; classroom and tutorial codes and areas from the college’s infrastructure list; the look of the rooms from the campus video. The video also names AI & ML, Web Technology, IoT and Cybersecurity labs, which the college lists no separate rooms for. Rooms without a code are placed by estimate.',
  depts: {
    cse: { label: 'CSE', color: '#8B5CF6', hex: 0x8b5cf6 },
    common: { label: 'Shared', color: '#94A3B8', hex: 0x94a3b8 },
  },
  rooms: ROOMS,
};
