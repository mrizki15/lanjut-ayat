// Unit checks for core.js — the rules an acceptance run can miss.
// Run: node app/tools/test_core.js
'use strict';
const assert = require('node:assert/strict');
const Core = require('../core.js');

const item = (surah, ayah, split_index) => ({ surah, ayah, split_index });

// ids are derived, never stored (dataset-contract §2)
assert.equal(Core.idOf(item(2, 196, 36)), '2:196:36');

// Ids sort lexicographically as strings: '100:10:2' before '99:1:2'.
// Parsing them as integers would reorder every shard and every list built
// from one, so the same link would land on different items per device.
const ids = [item(99, 1, 2), item(100, 10, 2), item(2, 196, 36)].sort(Core.byId);
assert.deepEqual(ids.map(Core.idOf), ['100:10:2', '2:196:36', '99:1:2']);

// Option order is a stable permutation, so two devices show the same layout.
const order = Core.seededOrder(4, '2:196:36');
assert.deepEqual([...order].sort(), [0, 1, 2, 3]);
assert.deepEqual(Core.seededOrder(4, '2:196:36'), order);
assert.notDeepEqual(Core.seededOrder(4, '2:196:37'), order);

// A set link's items and their order depend only on (items, seed, n): neither
// the order the shards were read in nor the clock may reach the answer.
const pool = [item(78, 1, 4), item(78, 2, 5), item(79, 3, 6), item(80, 4, 7), item(81, 5, 8)];
const setA = Core.seededSet(pool, 'k7q2', 3).map(Core.idOf);
const setB = Core.seededSet(pool.slice().reverse(), 'k7q2', 3).map(Core.idOf);
assert.deepEqual(setA, setB);
assert.equal(setA.length, 3);
assert.equal(new Set(setA).size, 3);
assert.notDeepEqual(Core.seededSet(pool, 'k7q3', 3).map(Core.idOf), setA);
// n larger than the pool is a short set, never a repeat of one item.
assert.equal(Core.seededSet(pool, 'k7q2', 99).length, pool.length);

console.log('core: all checks passed');
