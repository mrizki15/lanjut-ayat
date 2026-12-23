// Pure selection arithmetic — no DOM, so it can be tested with node.
// The two rules that matter: ids sort lexicographically as strings (a shard is
// emitted that way, and parsing them as integers would reorder any list built
// from them), and two devices opening the same link see the same items in the
// same order, because that order is a pure function of the id and the link.
(function (root) {
  const idOf = (it) => `${it.surah}:${it.ayah}:${it.split_index}`;

  function fnv1a(str) {
    let h = 0x811c9dc5;
    for (let i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return h >>> 0;
  }

  const byId = (a, b) => (idOf(a) < idOf(b) ? -1 : idOf(a) > idOf(b) ? 1 : 0);

  // Same option order on every device for the same item: the shareable link
  // for a question carries no result, so the options themselves have to match.
  function seededOrder(n, seed) {
    const a = Array.from({ length: n }, (_, i) => i);
    for (let i = n - 1; i > 0; i--) {
      const j = fnv1a(`${seed}#${i}`) % (i + 1);
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  // The set link's order: rank each item by a hash of (seed, id), then take the
  // first `n`. Sorting by id first means the input's order cannot leak in, so
  // the same (seed, scope, n) yields the same items in the same order wherever
  // the shards were loaded from — no date, no clock, no server (PRD D18).
  function seededSet(items, seed, n) {
    return items
      .slice()
      .sort(byId)
      .map((it) => ({ it, rank: fnv1a(`${seed}|${idOf(it)}`) }))
      .sort((a, b) => a.rank - b.rank || byId(a.it, b.it))
      .slice(0, n)
      .map((r) => r.it);
  }

  root.Core = { idOf, fnv1a, byId, seededOrder, seededSet };
  if (typeof module !== 'undefined') module.exports = root.Core;
})(typeof window !== 'undefined' ? window : globalThis);
