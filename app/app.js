'use strict';

// Lanjut Ayat — one daily question, no backend.
// Selection and streak arithmetic live in core.js; this file owns the DOM.

const { idOf, byId, seededOrder, selectIndex, advanceStreak } = window.Core;

const KEY = { pin: 'sambung.pin', streak: 'sambung.streak', answer: 'sambung.answer' };

const store = {
  get(k) { try { return JSON.parse(localStorage.getItem(k)); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* private mode: streak is best-effort */ } },
};

function dateStr(d) {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
const today = () => dateStr(new Date());
const yesterday = () => { const d = new Date(); d.setDate(d.getDate() - 1); return dateStr(d); };

const el = (id) => document.getElementById(id);
const show = (node, on = true) => { node.hidden = !on; };

function setNotice(html) {
  const n = el('notice');
  n.innerHTML = html;
  show(n, true);
}

function fail(message) {
  show(el('loading'), false);
  show(el('question'), false);
  show(el('answers'), false);
  const p = document.createElement('p');
  p.className = 'error';
  p.textContent = message;
  el('app').insertBefore(p, el('foot'));
}

function reportHref(item, choice) {
  const body = [
    `Item: ${idOf(item)}`,
    `Jawaban saya: ${choice || '(belum dijawab)'}`,
    '',
    'Masalah: ',
  ].join('\n');
  return `mailto:?subject=${encodeURIComponent(`Laporan soal Lanjut Ayat ${idOf(item)}`)}&body=${encodeURIComponent(body)}`;
}

function renderStreak(count, reset) {
  el('streak-label').textContent = `Runtutan ${count}`;
  if (reset) setNotice('<strong>Runtutan terputus.</strong> Kamu melewatkan satu hari, jadi runtutan mulai lagi dari nol.');
}

function answer(item, chosenText) {
  const correct = chosenText === item.correct_continuation;
  const day = today();
  const streak = advanceStreak(store.get(KEY.streak), day, yesterday());
  store.set(KEY.streak, { last: streak.last, count: streak.count });

  show(el('question'), false);
  show(el('answers'), false);

  const box = el('feedback');
  box.replaceChildren();

  const verdict = document.createElement('p');
  verdict.className = `verdict ${correct ? 'good' : 'bad'}`;
  verdict.textContent = correct ? 'Benar.' : 'Belum tepat.';
  box.append(verdict);

  box.append(answerLine(item.correct_continuation, `Lanjutan yang benar — ${item.surah}:${item.ayah}`, ''));

  if (!correct) {
    const src = item.distractors.find((d) => d.text === chosenText);
    box.append(answerLine(
      chosenText,
      src ? `Pilihanmu sebenarnya dari ${src.surah}:${src.ayah}` : 'Pilihanmu bukan lanjutan ayat ini.',
      'mine',
    ));
  }

  const note = document.createElement('p');
  note.className = 'note';
  note.style.margin = '0';
  note.textContent = `Runtutan ${streak.count}. Soal berikutnya pukul 00.00 waktu perangkatmu.`;
  box.append(note);

  show(box, true);
  // The two foot notes describe the streak and the offline scope; they belong
  // beside the result, and on the question state they cost the options a line.
  for (const n of document.querySelectorAll('.foot .note')) show(n, true);
  renderStreak(streak.count, streak.reset);
  el('report').href = reportHref(item, chosenText);
  show(el('report'), true);
}

function answerLine(text, ref, cls) {
  const div = document.createElement('div');
  div.className = `answer-line ${cls}`;
  div.innerHTML = '<p class="ar" dir="rtl" lang="ar"></p><span class="ref"></span>';
  div.querySelector('.ar').textContent = text;
  div.querySelector('.ref').textContent = ref;
  return div;
}

function renderQuestion(item, fragment, scopeLabel) {
  el('scope-label').textContent = `Lanjut Ayat · ${scopeLabel}`;
  el('fragment').textContent = fragment;
  show(el('question'), true);
  show(el('loading'), false);

  const options = [item.correct_continuation, ...item.distractors.map((d) => d.text)];
  const keys = ['أ', 'ب', 'ج', 'د'];
  const list = el('options');
  list.replaceChildren();
  for (const idx of seededOrder(options.length, idOf(item))) {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'option';
    btn.innerHTML = '<span class="key"></span><span class="text ar" dir="rtl" lang="ar"></span>';
    btn.querySelector('.key').textContent = keys[list.children.length];
    btn.querySelector('.text').textContent = options[idx];
    btn.addEventListener('click', () => {
      for (const b of list.querySelectorAll('button')) b.disabled = true;
      store.set(KEY.answer, { date: today(), id: idOf(item), choice: options[idx] });
      answer(item, options[idx]);
    });
    li.append(btn);
    list.append(li);
  }
  show(el('answers'), true);
  el('report').href = reportHref(item, '');
  show(el('report'), true);
}

async function getJSON(url) {
  const res = await fetch(url, { cache: 'default' });
  if (!res.ok) throw new Error(`${url} ${res.status}`);
  return res.json();
}

async function boot() {
  const params = new URLSearchParams(location.search);
  let index;
  try {
    index = await getJSON('data/index.json');
  } catch {
    fail('Tidak bisa memuat data. Sambungkan internet sekali, lalu buka lagi.');
    return;
  }

  const scope = index.shards[params.get('scope')] ? params.get('scope') : index.precache[0];
  const scopeLabel = scope === 'juz30' ? 'Juz 30' : scope;

  let shard, frags;
  try {
    [shard, frags] = await Promise.all([getJSON(`data/${scope}.json`), getJSON(`data/frag/${scope}.json`)]);
  } catch {
    fail(`Skope ${scopeLabel} butuh koneksi. Soal Juz 30 tetap bisa dimainkan offline setelah kunjungan pertama.`);
    return;
  }

  const enabled = shard.items.filter((i) => i.enabled).sort(byId);
  if (!enabled.length) {
    fail(`Skope ${scopeLabel} belum punya soal.`);
    return;
  }

  const day = today();
  const pinned = store.get(KEY.pin);
  let item = null;
  if (pinned && pinned.date === day && pinned.scope === scope) {
    // The question is pinned for the local date, so a dataset publish mid-day
    // cannot swap a half-answered question (dataset-contract §5).
    item = enabled.find((i) => idOf(i) === pinned.id) || null;
    if (!item) {
      // A publish dropped the pinned item. Say so and start the day over rather
      // than silently serving someone else's question under the same date.
      localStorage.removeItem(KEY.pin);
      localStorage.removeItem(KEY.answer);
      setNotice('<strong>Soal hari ini diperbarui.</strong> Data soal berubah, jadi kamu dapat soal baru.');
    }
  }
  // A reported item can be opened directly; also how the 360x640 fit test
  // reaches the longest continuation in the dataset.
  const forced = params.get('item');
  if (forced) item = enabled.find((i) => idOf(i) === forced) || item;
  if (!item) {
    item = enabled[selectIndex(scope, day, enabled.length)];
    store.set(KEY.pin, { date: day, scope, id: idOf(item), version: shard.dataset_version });
  }

  const fragment = frags[idOf(item)];
  if (!fragment) {
    fail('Data soal tidak lengkap. Coba muat ulang.');
    return;
  }

  const savedStreak = store.get(KEY.streak);
  let reset = false;
  if (savedStreak && savedStreak.count > 0 && savedStreak.last !== day && savedStreak.last !== yesterday()) {
    reset = true;
    savedStreak.count = 0;
    store.set(KEY.streak, savedStreak);
  }
  renderStreak(savedStreak ? savedStreak.count : 0, reset);

  const saved = store.get(KEY.answer);
  if (saved && saved.date === day && saved.id === idOf(item)) {
    el('scope-label').textContent = `Lanjut Ayat · ${scopeLabel}`;
    el('fragment').textContent = fragment;
    show(el('question'), true);
    show(el('loading'), false);
    answer(item, saved.choice);
  } else {
    renderQuestion(item, fragment, scopeLabel);
  }
}

if ('serviceWorker' in navigator) {
  addEventListener('load', () => navigator.serviceWorker.register('sw.js').catch(() => {}));
}

boot();
