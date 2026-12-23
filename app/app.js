'use strict';

// Lanjut Ayat — a drill over the juz or surah the learner picks, no backend.
// Selection arithmetic lives in core.js; this file owns the DOM.

const { idOf, seededOrder, seededSet } = window.Core;

const KEY = { sel: 'sambung.scope' };
// The retired daily's keys, cleared so nothing on a returning device still
// carries a streak or a pinned answer the product no longer has.
const LEGACY = ['sambung.pin', 'sambung.answer', 'sambung.streak'];

// The report queue and the suggestion inbox are one human, so they are one
// address: two literals drift the day he changes it.
const CONTACT = 'mochamadrizki2000@gmail.com';
const APP_VERSION = '1.1.0';

// A selection spanning many juz is many requests: a 20-juz choice is ~40
// requests / ~1 MB. The pool is capped and says so, rather than stalling.
const MAX_JUZ = 5;
const SET_MAX = 30;

const store = {
  get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode: selection is best-effort */ } },
};

const el = (id) => document.getElementById(id);
const show = (node, on = true) => { node.hidden = !on; };

let index = null;
let runningVersion = '';
let servedVersion = '';
let sel = { juz: [], surahs: [] };
let drill = null;
let pendingOffer = false;

function notice(html) {
  const n = el('notice');
  n.innerHTML = html;
  show(n, Boolean(html));
}

function fail(message) {
  show(el('loading'), false);
  show(el('picker'), false);
  show(el('question'), false);
  show(el('answers'), false);
  const p = document.createElement('p');
  p.className = 'error';
  p.textContent = message;
  el('app').insertBefore(p, el('foot'));
}

function reportHref(entry, choice) {
  const body = [
    `Item: ${idOf(entry)}`,
    `Juz: ${entry.juz}`,
    `Jawaban saya: ${choice || '(belum dijawab)'}`,
    '',
    'Masalah: ',
  ].join('\n');
  return `mailto:${CONTACT}?subject=${encodeURIComponent(`Laporan soal Lanjut Ayat ${idOf(entry)}`)}&body=${encodeURIComponent(body)}`;
}

function suggestHref(scopeLabel) {
  const body = [
    'Tulis di sini: apa yang bikin Lanjut Ayat lebih berguna untuk hafalanmu?',
    '',
    '—',
    `Versi aplikasi: ${APP_VERSION}`,
    `Cakupan: ${scopeLabel}`,
  ].join('\n');
  return `mailto:${CONTACT}?subject=${encodeURIComponent(`Saran Lanjut Ayat ${APP_VERSION}`)}&body=${encodeURIComponent(body)}`;
}

// The id rides in the link text as well as the body, so a report can be matched
// to a dataset entry from a screenshot without the user being asked anything.
function setReport(entry, choice) {
  const a = el('report');
  a.href = reportHref(entry, choice);
  a.textContent = `Laporkan soal ${idOf(entry)}`;
  show(a, true);
}

// ── Index helpers ────────────────────────────────────────────────────────────

function juzInfo(n) { return index.juz[n - 1]; }
function isOpen(n) { const j = juzInfo(n); return Boolean(j && j.open); }
// Served = what the build offers after fit exclusions, never the raw file.
function servedCount(n) { const j = juzInfo(n); return j ? Math.max(0, j.enabled - j.excluded_by_fit) : 0; }
function spans(surah) { return index.surah_juz[String(surah)] || []; }

function selectedJuz() {
  const set = new Set(sel.juz);
  for (const s of sel.surahs) for (const n of spans(s)) set.add(n);
  return [...set].filter(isOpen).sort((a, b) => a - b);
}

function portionFilter() {
  const whole = new Set(sel.juz);
  const only = new Set(sel.surahs);
  return (e) => whole.has(e.juz) || only.has(e.surah);
}

function labelFor(juzList) {
  if (juzList.length === 1) return `Juz ${juzList[0]}`;
  if (juzList.length <= 3) return `Juz ${juzList.join(', ')}`;
  return `${juzList.length} juz`;
}

// ── Picker ───────────────────────────────────────────────────────────────────

function buildJuzGrid() {
  const grid = el('juz-grid');
  grid.replaceChildren();
  for (let n = 1; n <= 30; n++) {
    const info = juzInfo(n);
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cell';
    btn.dataset.juz = String(n);
    btn.disabled = !info.open;
    btn.setAttribute('aria-pressed', String(sel.juz.includes(n)));
    btn.innerHTML = `<span class="num"></span><span class="sub"></span>`;
    btn.querySelector('.num').textContent = String(n);
    btn.querySelector('.sub').textContent = info.open ? `${servedCount(n)} soal` : 'belum dibuka';
    btn.addEventListener('click', () => {
      if (!info.open) return;
      sel.juz = sel.juz.includes(n) ? sel.juz.filter((x) => x !== n) : sel.juz.concat(n);
      persistSel();
      syncPicker();
    });
    grid.append(btn);
  }
}

const surahRow = (n) => {
  const li = document.createElement('li');
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'surah';
  btn.dataset.surah = String(n);
  const open = spans(n).every(isOpen);
  btn.disabled = !open;
  btn.setAttribute('aria-pressed', String(sel.surahs.includes(n)));
  btn.innerHTML = '<span class="snum"></span><span class="sname"></span><span class="sjuz"></span>';
  btn.querySelector('.snum').textContent = String(n);
  btn.querySelector('.sname').textContent = window.SURAHS[n - 1] || `Surah ${n}`;
  btn.querySelector('.sjuz').textContent = open
    ? `Juz ${spans(n).join(', ')}`
    : `Juz ${spans(n).join(', ')} · belum dibuka`;
  btn.addEventListener('click', () => {
    if (!open) return;
    sel.surahs = sel.surahs.includes(n) ? sel.surahs.filter((x) => x !== n) : sel.surahs.concat(n);
    persistSel();
    syncPicker();
  });
  li.append(btn);
  return li;
};

function buildSurahList() {
  const list = el('surah-list');
  list.replaceChildren();
  for (let n = 1; n <= 114; n++) list.append(surahRow(n));
}

function filterSurahs() {
  const q = el('surah-q').value.trim().toLowerCase();
  for (const li of el('surah-list').children) {
    const n = li.firstChild.dataset.surah;
    const name = li.firstChild.querySelector('.sname').textContent.toLowerCase();
    li.hidden = Boolean(q) && !name.includes(q) && !n.startsWith(q);
  }
}

function persistSel() { store.set(KEY.sel, sel); }

function syncPicker() {
  const list = selectedJuz();
  for (const cell of el('juz-grid').children) {
    cell.setAttribute('aria-pressed', String(sel.juz.includes(Number(cell.dataset.juz))));
  }
  for (const li of el('surah-list').children) {
    const b = li.firstChild;
    b.setAttribute('aria-pressed', String(sel.surahs.includes(Number(b.dataset.surah))));
  }
  const capped = list.slice(0, MAX_JUZ);
  const total = capped.reduce((s, n) => s + servedCount(n), 0);
  let text = '';
  if (!list.length) text = 'Pilih juz atau surah dulu.';
  else if (list.length > MAX_JUZ) text = `${total} soal · ${capped.length} juz dimuat sekaligus (maksimal ${MAX_JUZ}; pilihanmu tetap tersimpan)`;
  else text = `${total} soal · ${labelFor(list)}`;
  el('counts').textContent = text;
  el('start').disabled = !list.length;
}

function showPicker(msg) {
  show(el('question'), false);
  show(el('answers'), false);
  show(el('feedback'), false);
  show(el('loading'), false);
  show(el('picker'), true);
  show(el('change'), false);
  show(el('share-set'), false);
  el('scope-strip').textContent = 'Lanjut Ayat';
  el('prompt').textContent = 'Lanjutannya?';
  notice(msg || '');
  buildJuzGrid();
  buildSurahList();
  filterSurahs();
  syncPicker();
  offerIfPending();
}

// ── Question + answer ────────────────────────────────────────────────────────

function answerLine(text, ref, cls) {
  const div = document.createElement('div');
  div.className = `answer-line ${cls}`;
  div.innerHTML = '<p class="ar" dir="rtl" lang="ar"></p><span class="ref"></span>';
  div.querySelector('.ar').textContent = text;
  div.querySelector('.ref').textContent = ref;
  return div;
}

function button(text, cls, onclick) {
  const b = document.createElement('button');
  b.type = 'button';
  b.className = cls;
  b.textContent = text;
  b.addEventListener('click', onclick);
  return b;
}

function ask(entry) {
  drill.current = entry;
  drill.answered = false;
  drill.lastId = idOf(entry);
  el('fragment').textContent = entry.frag;
  el('prompt').textContent = drill.set && !drill.setDone
    ? `Lanjutannya? · Soal ${drill.setI} dari ${drill.set.list.length}`
    : 'Lanjutannya?';

  const options = [entry.correct_continuation, ...entry.distractors.map((d) => d.text)];
  const keys = ['أ', 'ب', 'ج', 'د'];
  const list = el('options');
  list.replaceChildren();
  for (const idx of seededOrder(options.length, idOf(entry))) {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'option';
    btn.dataset.text = options[idx];
    btn.innerHTML = '<span class="key"></span><span class="text ar" dir="rtl" lang="ar"></span>';
    btn.querySelector('.key').textContent = keys[list.children.length];
    btn.querySelector('.text').textContent = options[idx];
    btn.addEventListener('click', () => {
      for (const b of list.querySelectorAll('button')) b.disabled = true;
      answer(entry, options[idx]);
    });
    li.append(btn);
    list.append(li);
  }

  show(el('loading'), false);
  show(el('question'), true);
  show(el('answers'), true);
  el('feedback').replaceChildren();
  show(el('feedback'), false);
  setReport(entry, '');
}

function answer(entry, choice) {
  drill.answered = true;
  const correct = choice === entry.correct_continuation;
  for (const b of el('options').querySelectorAll('button')) {
    b.disabled = true;
    if (b.dataset.text === entry.correct_continuation) b.classList.add('correct');
    else if (b.dataset.text === choice) b.classList.add('wrong');
  }

  if (correct) {
    if (drill.review) drill.wrong = drill.wrong.filter((e) => idOf(e) !== idOf(entry));
  } else if (!drill.wrong.some((e) => idOf(e) === idOf(entry))) {
    drill.wrong.push(entry);
  }

  const box = el('feedback');
  box.replaceChildren();

  const verdict = document.createElement('p');
  verdict.className = `verdict ${correct ? 'good' : 'bad'}`;
  verdict.textContent = correct ? 'Benar.' : 'Belum tepat.';
  box.append(verdict);

  box.append(answerLine(entry.correct_continuation, `Lanjutan yang benar — ${entry.surah}:${entry.ayah}`, ''));

  if (!correct) {
    const src = entry.distractors.find((d) => d.text === choice);
    box.append(answerLine(
      choice,
      src ? `Pilihanmu sebenarnya dari ${src.surah}:${src.ayah}` : 'Pilihanmu bukan lanjutan ayat ini.',
      'mine',
    ));
  }

  const actions = document.createElement('div');
  actions.className = 'actions';
  actions.append(button('Soal berikutnya', 'primary', askNext));
  actions.append(button('Selesai', '', () => showPicker()));
  if (drill.wrong.length) {
    actions.append(button(`Ulangi yang salah (${drill.wrong.length})`, '', () => {
      drill.queue = drill.wrong.slice();
      drill.review = true;
      askNext();
    }));
  }
  box.append(actions);

  show(box, true);
  setReport(entry, choice);
  offerIfPending();
}

function randomEntry() {
  const pool = drill.pool;
  if (!pool.length) return null;
  if (pool.length === 1) return pool[0];
  let e;
  do { e = pool[Math.floor(Math.random() * pool.length)]; } while (idOf(e) === drill.lastId);
  return e;
}

function askNext() {
  let entry = null;
  if (drill.queue.length) entry = drill.queue.shift();
  else if (drill.review) drill.review = false;
  if (!entry && drill.set && drill.setI < drill.set.list.length) {
    entry = drill.set.list[drill.setI++];
  } else if (!entry && drill.set) {
    drill.setDone = true;
  }
  if (!entry) entry = randomEntry();
  if (!entry) { showPicker('<strong>Tidak ada soal untuk pilihan ini.</strong>'); return; }
  ask(entry);
}

function resumeDrill() {
  show(el('picker'), false);
  show(el('change'), true);
  show(el('share-set'), true);
  show(el('loading'), false);
  el('scope-strip').textContent = `Lanjut Ayat · ${drill.label}`;
  if (drill.current) {
    // Ganti must not discard the drill: the same question (and its feedback,
    // if it was answered) comes back exactly as it was left.
    show(el('question'), true);
    show(el('answers'), true);
    show(el('feedback'), drill.answered);
    return;
  }
  askNext();
}

// ── Drill entry ──────────────────────────────────────────────────────────────

async function getJSON(url) {
  const res = await fetch(url, { cache: 'default' });
  if (!res.ok) throw new Error(`${url} ${res.status}`);
  return res.json();
}

async function loadPool(juzList) {
  const results = await Promise.all(juzList.map(async (n) => {
    const tag = `juz${String(n).padStart(2, '0')}`;
    try {
      const [shard, frags] = await Promise.all([
        getJSON(`/data/${tag}.json`),
        getJSON(`/data/frag/${tag}.json`),
      ]);
      const entries = shard.items
        .filter((it) => it.enabled)
        .map((it) => Object.assign({}, it, { frag: frags[idOf(it)] }))
        .filter((e) => e.frag);
      return { n, ok: entries.length > 0, entries };
    } catch {
      return { n, ok: false, entries: [] };
    }
  }));
  // All or nothing: a half-populated pool would drill a portion the learner
  // did not choose without saying so.
  const bad = results.find((r) => !r.ok);
  if (bad) throw new Error(`Juz ${bad.n} butuh koneksi.`);
  return results.flatMap((r) => r.entries);
}

function drillKey(juzList) { return JSON.stringify([juzList, sel.juz.slice().sort(), sel.surahs.slice().sort()]); }

async function startDrill(juzList, opts = {}) {
  const list = juzList.slice(0, MAX_JUZ);
  const key = drillKey(list);
  if (!opts.set && drill && drill.key === key) return resumeDrill();

  show(el('picker'), false);
  show(el('question'), false);
  show(el('answers'), false);
  show(el('feedback'), false);
  show(el('change'), true);
  show(el('share-set'), true);
  show(el('loading'), true);
  el('loading').textContent = 'Memuat…';

  let entries;
  try {
    entries = await loadPool(list);
  } catch (err) {
    show(el('loading'), false);
    show(el('change'), false);
    showPicker(`<strong>${err.message}</strong> Tidak ada soal yang dimuat — pilih lagi.`);
    return;
  }

  const keep = opts.keep || portionFilter();
  const pool = entries.filter(keep);
  if (!pool.length) {
    show(el('loading'), false);
    showPicker('<strong>Tidak ada soal untuk pilihan ini.</strong>');
    return;
  }

  const label = labelFor(list);
  drill = {
    pool,
    key,
    juzList: list,
    label,
    wrong: [],
    queue: [],
    review: false,
    lastId: null,
    current: null,
    set: opts.set || null,
    setI: 0,
    setDone: false,
  };

  el('scope-strip').textContent = `Lanjut Ayat · ${label}`;
  el('suggest').href = suggestHref(label);
  askNext();
}

function beginFromPicker() {
  const list = selectedJuz();
  if (!list.length) return;
  startDrill(list, {});
}

// ── Links ────────────────────────────────────────────────────────────────────

function unavailable(msg) {
  showPicker(`<strong>${msg}</strong>`);
}

async function openQuestion(q) {
  const m = /^(\d+):(\d+)$/.exec(q || '');
  if (!m) return unavailable('Soal ini sudah tidak tersedia.');
  const surah = Number(m[1]);
  const ayah = Number(m[2]);
  const openJuz = spans(surah).find(isOpen);
  if (!openJuz) return unavailable('Soal ini sudah tidak tersedia.');

  sel = { juz: [], surahs: [surah] };
  let entries;
  try {
    entries = await loadPool([openJuz]);
  } catch (err) {
    return unavailable(err.message);
  }
  const entry = entries
    .filter((e) => e.surah === surah && e.ayah === ayah)
    .sort((a, b) => a.split_index - b.split_index)[0];
  if (!entry) return unavailable('Soal ini sudah tidak tersedia.');

  drill = {
    pool: entries, key: '', juzList: [openJuz], label: `Juz ${openJuz}`,
    wrong: [], queue: [], review: false, lastId: null, current: null,
    set: null, setI: 0, setDone: false,
  };
  show(el('picker'), false);
  show(el('loading'), false);
  show(el('change'), true);
  show(el('share-set'), true);
  el('scope-strip').textContent = `Lanjut Ayat · ${entry.surah}:${entry.ayah}`;
  el('suggest').href = suggestHref(`Juz ${openJuz}`);
  ask(entry);
}

async function openSet(params) {
  const raw = params.get('scope') || '';
  const seed = params.get('s') || '';
  const n = Math.min(SET_MAX, Math.max(1, Number(params.get('n')) || 10));

  let juzList = [];
  let m;
  if ((m = /^juz(\d{1,2})$/.exec(raw))) juzList = [Number(m[1])];
  else if ((m = /^(?:surah[:_-]?)?(\d{1,3})$/.exec(raw))) juzList = spans(Number(m[1]));
  else return unavailable('Set ini sudah tidak tersedia.');

  juzList = juzList.filter((x) => x >= 1 && x <= 30);
  if (!juzList.length || !juzList.every(isOpen)) {
    return unavailable('Set ini memakai juz yang belum dibuka.');
  }
  if (!seed) return unavailable('Set ini sudah tidak tersedia.');

  let entries;
  try {
    entries = await loadPool(juzList);
  } catch (err) {
    return unavailable(err.message);
  }
  const list = seededSet(entries, seed, n);
  if (!list.length) return unavailable('Set ini sudah tidak tersedia.');

  const moved = params.get('v') && params.get('v') !== runningVersion;
  sel = { juz: juzList, surahs: [] };
  drill = {
    pool: entries, key: '', juzList, label: labelFor(juzList),
    wrong: [], queue: [], review: false, lastId: null, current: null,
    set: { list }, setI: 0, setDone: false,
  };
  show(el('picker'), false);
  show(el('loading'), false);
  show(el('change'), true);
  show(el('share-set'), true);
  el('scope-strip').textContent = `Lanjut Ayat · ${drill.label}`;
  el('suggest').href = suggestHref(drill.label);
  // The link names the dataset it was made from; a publish since then moves
  // items, and the set says so instead of substituting them silently.
  if (moved) notice('Set ini dibuat dari data yang berbeda, jadi nomor soalnya bisa bergeser.');
  askNext();
}

function shareSetHref() {
  const bytes = new Uint32Array(1);
  crypto.getRandomValues(bytes);
  const seed = bytes[0].toString(36);
  const scope = drill && drill.juzList.length === 1 ? `juz${drill.juzList[0]}` : '';
  if (!scope) return '';
  return `${location.origin}/set?s=${seed}&scope=${scope}&n=10&v=${encodeURIComponent(runningVersion)}`;
}

function onShareSet() {
  const href = shareSetHref();
  if (!href) { notice('Tautan set butuh satu juz saja — pilih satu juz dulu.'); return; }
  if (navigator.clipboard) navigator.clipboard.writeText(href).catch(() => {});
  notice(`Tautan set: <a href="${href}">${href}</a>`);
}

function openRoute(kind, n) {
  if (kind === 'juz') {
    if (!isOpen(n)) return showPicker(`<strong>Juz ${n} belum dibuka.</strong>`);
    sel = { juz: [n], surahs: [] };
  } else {
    const sp = spans(n);
    if (!sp.length) return showPicker('<strong>Surah itu tidak ada.</strong>');
    if (!sp.every(isOpen)) return showPicker(`<strong>Surah ${n} ada di juz yang belum dibuka.</strong>`);
    sel = { juz: [], surahs: [n] };
  }
  persistSel();
  startDrill(selectedJuz(), {});
}

// ── Update offer ─────────────────────────────────────────────────────────────

function showVersion() {
  const v = el('ver');
  v.textContent = servedVersion && servedVersion !== runningVersion
    ? `Versi data ${runningVersion} → ${servedVersion}`
    : `Versi data ${runningVersion}`;
  show(v, true);
}

// A learner mid-question is not interrupted: the offer waits for the answer.
function updateAllowed() { return el('question').hidden || !el('feedback').hidden; }

function offerIfPending() {
  if (!pendingOffer || !updateAllowed()) return;
  pendingOffer = false;
  const box = el('update');
  box.replaceChildren();
  const b = button('Muat ulang', 'link', () => location.reload());
  box.append('Data terbaru tersedia — ', b);
  show(box, true);
}

async function checkForUpdate() {
  if (!runningVersion) return; // still booting (or handing over to a new worker)
  try {
    const res = await fetch('/data/index.json', { cache: 'no-store' });
    if (!res.ok) return;
    servedVersion = (await res.json()).dataset_version;
  } catch { return; /* offline: the running copy stays */ }
  showVersion();
  if (servedVersion !== runningVersion) {
    pendingOffer = true;
    offerIfPending();
  }
}

// Only reachable with a pre-M4 dataset, i.e. a first load after this release:
// the old worker's cache is dropped when the new one activates, so the reload
// on `controllerchange` is where the new index and shards come from.
function handOverToNewWorker() {
  const sw = navigator.serviceWorker;
  if (sw && sw.controller) {
    const giveUp = setTimeout(() => {
      fail('Tidak bisa memuat data. Sambungkan internet sekali, lalu buka lagi.');
    }, 8000);
    sw.addEventListener('controllerchange', () => {
      clearTimeout(giveUp);
      location.reload();
    }, { once: true });
    return;
  }
  location.reload();
}

// ── Boot ─────────────────────────────────────────────────────────────────────

async function boot() {
  for (const k of LEGACY) { try { localStorage.removeItem(k); } catch { /* private mode */ } }
  el('suggest').href = suggestHref('Juz 30');
  el('change').addEventListener('click', () => showPicker());
  el('start').addEventListener('click', beginFromPicker);
  el('surah-q').addEventListener('input', filterSurahs);
  el('share-set').addEventListener('click', onShareSet);

  try {
    index = await getJSON('/data/index.json');
  } catch {
    fail('Tidak bisa memuat data. Sambungkan internet sekali, lalu buka lagi.');
    return;
  }
  // A device updating from the previous release: the old worker answers the
  // index from its own cache, in the old shape (no `juz`). The new worker is
  // already installing and claims the page within a second — reload then.
  if (!Array.isArray(index.juz)) return handOverToNewWorker();
  runningVersion = index.dataset_version;
  servedVersion = runningVersion;
  showVersion();

  const saved = store.get(KEY.sel);
  if (saved && Array.isArray(saved.juz) && Array.isArray(saved.surahs)) {
    sel = {
      juz: saved.juz.filter((n) => Number.isInteger(n) && n >= 1 && n <= 30),
      surahs: saved.surahs.filter((n) => Number.isInteger(n) && n >= 1 && n <= 114),
    };
  }
  // The lede has done its job for the crawler; on a 360 dp screen the space
  // belongs to the grid the 30 cells have to fit into.
  show(el('lede'), false);

  const params = new URLSearchParams(location.search);
  const path = location.pathname;
  const m = /^\/juz\/(\d+)\/?$/.exec(path) || /^\/surah\/(\d+)\/?$/.exec(path);

  if (params.get('q')) return openQuestion(params.get('q'));
  if (path === '/set' || params.get('s')) return openSet(params);
  if (m) return openRoute(path.startsWith('/surah') ? 'surah' : 'juz', Number(m[1]));
  if (params.get('scope')) {
    // `?scope=` was the daily's deeplink. Juz 30 still means the drill; every
    // other value was a retired bucket or a locked juz, and lands on the picker.
    if (params.get('scope') === 'juz30' && isOpen(30)) return openRoute('juz', 30);
    return showPicker();
  }
  const list = selectedJuz();
  if (list.length) return startDrill(list, {});
  showPicker();
}

if ('serviceWorker' in navigator) {
  addEventListener('load', async () => {
    try {
      const reg = await navigator.serviceWorker.register('/sw.js');
      reg.update();
      reg.addEventListener('updatefound', () => {
        const sw = reg.installing;
        if (sw) {
          sw.addEventListener('statechange', () => {
            if (sw.state === 'installed' && navigator.serviceWorker.controller) checkForUpdate();
          });
        }
      });
      navigator.serviceWorker.addEventListener('controllerchange', checkForUpdate);
    } catch { /* the service worker is an enhancement, not a requirement */ }
    checkForUpdate();
  });
}

// A resumed app (installed PWA back from the background) never navigates, so
// the load-time check does not run again; a publish is seen on the way back.
document.addEventListener('visibilitychange', () => { if (!document.hidden) checkForUpdate(); });

boot();
