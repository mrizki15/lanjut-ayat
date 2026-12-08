// Pure selection and streak arithmetic — no DOM, so it can be tested with node.
// The two rules that matter: ids sort lexicographically as strings (a shard is
// emitted that way, and parsing them as integers would silently change
// everyone's question of the day), and a streak only advances on a calendar day
// that follows the last one.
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

  function dateStr(d) {
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }

  // Same option order on every device for the same item, so a score is comparable.
  function seededOrder(n, seed) {
    const a = Array.from({ length: n }, (_, i) => i);
    for (let i = n - 1; i > 0; i--) {
      const j = fnv1a(`${seed}#${i}`) % (i + 1);
      [a[i], a[j]] = [a[j], a[i]];
    }
    return a;
  }

  const selectIndex = (scope, day, n) => fnv1a(`${scope}\n${day}`) % n;

  // `prevDay` is the calendar day before `day`; anything older is a missed day.
  function advanceStreak(streak, day, prevDay) {
    const s = streak || { last: null, count: 0 };
    if (s.last === day) return { last: day, count: s.count, reset: false };
    if (s.last === prevDay) return { last: day, count: s.count + 1, reset: false };
    return { last: day, count: 1, reset: s.count > 0 };
  }

  root.Core = { idOf, fnv1a, byId, dateStr, seededOrder, selectIndex, advanceStreak };
  if (typeof module !== 'undefined') module.exports = root.Core;
})(typeof window !== 'undefined' ? window : globalThis);
