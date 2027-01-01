// Each block of twenty has the same ages. Ties extend across blocks.
const tabs = [
  { id: 20, rev: 5, idle: 45, blockers: 0 },
  { id: 3, rev: 4, idle: 30, blockers: 0 },
  { id: 1, rev: 1, idle: 29, blockers: 0 },
  { id: 4, rev: 1, idle: 120, blockers: 1 }, // Active
  { id: 6, rev: 1, idle: 120, blockers: 2 }, // Audio
  { id: 2, rev: 2, idle: 45, blockers: 0 },
  { id: 7, rev: 1, idle: 120, blockers: 4 }, // Sleeping
  { id: 8, rev: 1, idle: 120, blockers: 8 }, // Pinned
  { id: 9, rev: 1, idle: 120, blockers: 16 }, // Call
  { id: 10, rev: 1, idle: 120, blockers: 32 }, // Draft
  { id: 11, rev: 1, idle: 120, blockers: 64 }, // Private (synthetic only)
  { id: 18, rev: 12, idle: 90, blockers: 0 },
  { id: 12, rev: 1, idle: 120, blockers: 128 }, // Visible
  { id: 13, rev: 3, idle: 0, blockers: 0 },
  { id: 14, rev: 1, idle: 120, blockers: 256 }, // Capture
  { id: 15, rev: 1, idle: 120, blockers: 512 }, // Transfer
  { id: 16, rev: 1, idle: 120, blockers: 1024 }, // Protected
  { id: 17, rev: 1, idle: 120, blockers: 2048 }, // Unknown state
  { id: 5, rev: 1, idle: 90, blockers: 0 },
  { id: 19, rev: 1, idle: 120, blockers: 4096 }, // Picture in picture
];

// Expected IDs are specified independently of both implementations.
const expectedGroups = [[5, 18], [2, 20], [3]];

export function fixture(count) {
  const offsets = Array.from({ length: count / tabs.length }, (_, i) => i * tabs.length);
  const records = offsets.flatMap(offset => tabs.map(tab => ({ ...tab, id: tab.id + offset })));
  const ids = expectedGroups.flatMap(group => offsets.flatMap(offset => group.map(id => id + offset)));
  const byId = new Map(records.map(tab => [tab.id, tab]));
  const candidates = ids.map(id => {
    const { rev, idle } = byId.get(id);
    return { id, rev, score: idle };
  });
  return {
    request: { v: 1, id: count, epoch: 9, kind: 'rankSleep', threshold: 30, tabs: records },
    expected: { v: 1, id: count, epoch: 9, candidates },
  };
}
