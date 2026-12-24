// blockRooms — shared helpers for academic blocks whose rooms are modelled in 3D (Mech & EEE, CSE).
// Each block's own file (mechEeeRooms.js, cseRooms.js) exports a descriptor:
//   { id, name, blurb, depts: { key: { label, color, hex } }, rooms: [{ id, code?, name, dept, floor, kind, area, facts }] }
// where facts are [source, text] pairs. These helpers turn it into the twin's "Floor Plan Layout" data.

export const FLOORS = ['Ground floor', 'First floor', 'Second floor'];
// Fact sources: lab pages, campus video, the college's infrastructure (rooms) list, and our own size-based matching
export const W = 'website', V = 'video', I = 'infra', M = 'matched';

export const SOURCE_LABEL = { [W]: 'college website', [V]: 'campus video', [I]: 'college infrastructure list', [M]: 'matched by room size' };

// Card type in the twin's floor-plan grid (the same types the other blocks use); anything else is a lab
const CARD = { office: 'hod', hod: 'hod', meeting: 'cabin', staffroom: 'cabin', cabins: 'cabin', examcell: 'cabin',
  commonroom: 'cabin', classroom: 'class', tutorial: 'class', seminar: 'seminar', washroom: 'washroom' };

export const isLab = (r) => !CARD[r.kind];

/** layoutData in the twin's format: one entry per floor, each room a card whose 3D View opens its interior. */
export function blockLayout(block) {
  return ['Ground Floor', 'First Floor', 'Second Floor'].map((floor, i) => ({
    floor,
    rooms: block.rooms.filter((r) => r.floor === i).map((r) => ({
      type: CARD[r.kind] || 'lab',
      label: r.code ? `${r.name} (${r.code})` : r.name,
      id: r.code || r.id,
      blockRoom: { block: block.id, room: r.id },   // opens this room's interior instead of the classroom walkthrough
    })),
  }));
}

/** The twin's `stats` for a block: counts for the building panel plus the layout cards. */
export const blockStats = (block) => ({
  floors: 3,
  classes: block.rooms.filter((r) => r.kind === 'classroom').length,
  labs: block.rooms.filter(isLab).length,
  staffCabins: block.rooms.filter((r) => ['office', 'hod', 'staffroom', 'cabins', 'examcell', 'meeting'].includes(r.kind)).length,
  washrooms: block.rooms.filter((r) => r.kind === 'washroom').length,
  layoutData: blockLayout(block),
});
