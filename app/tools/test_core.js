// Unit checks for core.js — the two rules an acceptance run can miss.
// Run: node app/tools/test_core.js
'use strict';
const assert = require('node:assert/strict');
const Core = require('../core.js');

const item = (surah, ayah, split_index) => ({ surah, ayah, split_index });

// ids are derived, never stored (dataset-contract §2)
assert.equal(Core.idOf(item(2, 196, 36)), '2:196:36');

// Ids sort lexicographically as strings: '100:10:2' before '99:1:2'.
// Parsing them as integers would reorder every shard and change everyone's
// question of the day.
const ids = [item(99, 1, 2), item(100, 10, 2), item(2, 196, 36)].sort(Core.byId);
assert.deepEqual(ids.map(Core.idOf), ['100:10:2', '2:196:36', '99:1:2']);

// Selection is a pure function of (scope, local date) and always in range.
const n = 230;
const a = Core.selectIndex('juz30', '2026-12-08', n);
assert.equal(a, Core.selectIndex('juz30', '2026-12-08', n));
assert.ok(a >= 0 && a < n);
assert.notEqual(a, Core.selectIndex('juz30', '2026-12-09', n)); // rotates daily
assert.notEqual(a, Core.selectIndex('juz01_05', '2026-12-08', n)); // scoped

// Option order is a stable permutation, so two devices show the same layout.
const order = Core.seededOrder(4, '2:196:36');
assert.deepEqual([...order].sort(), [0, 1, 2, 3]);
assert.deepEqual(Core.seededOrder(4, '2:196:36'), order);

// Streak: same day is a no-op, the next day increments, a gap resets.
assert.deepEqual(Core.advanceStreak({ last: '2026-12-08', count: 3 }, '2026-12-08', '2026-12-07'),
  { last: '2026-12-08', count: 3, reset: false });
assert.deepEqual(Core.advanceStreak({ last: '2026-12-07', count: 3 }, '2026-12-08', '2026-12-07'),
  { last: '2026-12-08', count: 4, reset: false });
assert.deepEqual(Core.advanceStreak({ last: '2026-12-05', count: 9 }, '2026-12-08', '2026-12-07'),
  { last: '2026-12-08', count: 1, reset: true });
assert.deepEqual(Core.advanceStreak(null, '2026-12-08', '2026-12-07'),
  { last: '2026-12-08', count: 1, reset: false });

// Local date is the device's own calendar date, not UTC.
assert.equal(Core.dateStr(new Date(2026, 11, 8, 23, 30)), '2026-12-08');
assert.equal(Core.dateStr(new Date(2026, 0, 1, 0, 5)), '2026-01-01');

// The card's "Hari N" is a count of dates from the launch epoch, not of the
// user's streak, and a clock set before the epoch must not print a day 0.
// Every date here is derived from Core.EPOCH, the one constant Rizki sets at
// go-live (RAID R18), so setting it does not break this suite — the literals on
// the right are what prove the arithmetic, and a launch morning that does not
// read Hari 1 fails the first assertion.
const plusDays = (n) => {
  const [y, m, d] = Core.EPOCH.split('-').map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + n));
  return `${t.getUTCFullYear()}-${String(t.getUTCMonth() + 1).padStart(2, '0')}-${String(t.getUTCDate()).padStart(2, '0')}`;
};
assert.equal(Core.dayNumber(Core.EPOCH), 1);
assert.equal(Core.dayNumber(plusDays(1)), 2);
assert.equal(Core.dayNumber(plusDays(24)), 25);       // across the year boundary
assert.equal(Core.dayNumber(plusDays(-1)), 1);        // a clock before the epoch clamps
assert.equal(Core.dayNumber(plusDays(365)), 366);     // a leap year does not drift

console.log(`core: all checks passed — EPOCH ${Core.EPOCH}, today ${Core.dateStr(new Date())} reads Hari ${Core.dayNumber(Core.dateStr(new Date()))}`);
