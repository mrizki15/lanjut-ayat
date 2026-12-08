'use strict';

// Lanjut Ayat — one daily question, no backend.
// Selection and streak arithmetic live in core.js; this file owns the DOM.

const { idOf, byId, seededOrder, selectIndex, advanceStreak, dayNumber } = window.Core;

const KEY = { pin: 'sambung.pin', streak: 'sambung.streak', answer: 'sambung.answer' };

// The report queue and the suggestion inbox are one human, so they are one
// address: two literals drift the day he changes it. Bump APP_VERSION on a
// release — it is what tells a suggestion apart from a bug report in the inbox.
const CONTACT = 'mochamadrizki2000@gmail.com';
const APP_VERSION = '1.0.0';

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
  return `mailto:${CONTACT}?subject=${encodeURIComponent(`Laporan soal Lanjut Ayat ${idOf(item)}`)}&body=${encodeURIComponent(body)}`;
}

function suggestHref(scope) {
  const body = [
    'Tulis di sini: apa yang bikin Lanjut Ayat lebih berguna untuk hafalanmu?',
    '',
    '—',
    `Versi aplikasi: ${APP_VERSION}`,
    `Skope: ${scope}`,
  ].join('\n');
  return `mailto:${CONTACT}?subject=${encodeURIComponent(`Saran Lanjut Ayat ${APP_VERSION}`)}&body=${encodeURIComponent(body)}`;
}

// The id rides in the link text as well as the body, so a report can be matched
// to a dataset entry from a screenshot without the user being asked anything.
function setReport(item, choice) {
  const a = el('report');
  a.href = reportHref(item, choice);
  a.textContent = `Laporkan soal ${idOf(item)}`;
  show(a, true);
}

function renderStreak(count, reset) {
  el('streak-label').textContent = `Runtutan ${count}`;
  if (reset) setNotice('<strong>Runtutan terputus.</strong> Kamu melewatkan satu hari, jadi runtutan mulai lagi dari nol.');
}

// ── Share card ───────────────────────────────────────────────────────────────
// 1080×1920 (9:16), drawn client-side. The name and the score carry the largest
// type on the card because those are what survives a WhatsApp thumbnail; the URL
// is drawn as text as well as shared as a link, because a reader retypes on a
// device that cannot tap a picture. Drawn, never screenshotted: a screenshot
// would carry the browser chrome and the wrong aspect ratio.

const CARD = { w: 1080, h: 1920, pad: 88 };
const CARD_URL = 'lanjutayat.my.id';
const CAPTION = 'Satu soal sambung ayat hari ini. Lanjutannya apa?';

function drawCard(ctx, d) {
  const { w, h, pad } = CARD;
  const inner = w - pad * 2;
  const sans = (weight, size) => `${weight} ${size}px system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif`;
  const arabic = (size) => `400 ${size}px "Amiri Quran", 'Scheherazade New', serif`;
  const fg = '#f4f1ea';
  const dim = '#9a958c';
  const good = '#7fd4a0';

  ctx.fillStyle = '#0e0f11';
  ctx.fillRect(0, 0, w, h);
  ctx.textBaseline = 'top';
  ctx.direction = 'ltr';
  ctx.textAlign = 'left';

  let y = 96;

  ctx.fillStyle = fg;
  ctx.font = sans(700, 112);
  ctx.fillText('Lanjut Ayat', pad, y);
  y += 112 + 20;

  // The mechanic, or a stranger reads the name as a Qur'an reader app.
  ctx.fillStyle = dim;
  ctx.font = sans(400, 42);
  ctx.fillText('Kuis sambung ayat', pad, y);
  y += 42 + 40;

  ctx.fillStyle = good;
  ctx.fillRect(pad, y, 132, 4);
  y += 4 + 44;

  ctx.fillStyle = dim;
  ctx.font = sans(400, 48);
  ctx.fillText(`${d.scope} · Hari ${d.n}`, pad, y);
  y += 48 + 84;

  ctx.font = sans(400, 36);
  ctx.fillText('Skor', pad, y);
  y += 36 + 10;

  ctx.fillStyle = fg;
  ctx.font = sans(700, 300);
  ctx.fillText(d.score, pad, y);
  y += 340 + 34;

  ctx.fillStyle = dim;
  ctx.font = sans(400, 58);
  ctx.fillText(`Runtutan ${d.streak}`, pad, y);
  y += 58 + 72;

  ctx.fillStyle = '#2a2c31';
  ctx.fillRect(pad, y, inner, 2);
  y += 2 + 56;

  // One fillText per option, at a size that fits the line. A long option shrinks;
  // it is never wrapped or clipped, because clipped Qur'an text is a correctness
  // bug rather than a layout one. median option in juz30 is 21 chars, so the
  // shrink only bites on the long scopes.
  ctx.direction = 'rtl';
  ctx.textAlign = 'right';
  for (const o of d.options) {
    let size = 56;
    ctx.font = arabic(size);
    const wide = ctx.measureText(o.text).width;
    if (wide > inner) size = (56 * inner) / wide;
    ctx.font = arabic(size);
    ctx.fillStyle = o.right ? good : dim;
    ctx.fillText(o.text, w - pad, y);
    y += 120;
  }

  ctx.direction = 'ltr';
  ctx.textAlign = 'left';
  ctx.fillStyle = '#2a2c31';
  ctx.fillRect(pad, h - pad - 112, inner, 2);
  ctx.fillStyle = fg;
  ctx.font = sans(600, 56);
  ctx.fillText(CARD_URL, pad, h - pad - 56);
}

async function shareCard(d) {
  const canvas = document.createElement('canvas');
  canvas.width = CARD.w;
  canvas.height = CARD.h;
  const ctx = canvas.getContext('2d');
  // Without this the first draw can race the webfont and fall back to a serif
  // face; the stack ends at serif, so the worst case is a different Arabic face,
  // not tofu.
  await document.fonts.load('400 56px "Amiri Quran"');
  drawCard(ctx, d);

  const blob = await new Promise((res) => canvas.toBlob(res, 'image/png'));
  const file = new File([blob], `lanjut-ayat-hari-${d.n}.png`, { type: 'image/png' });

  // shortcut: the awaits above spend the click's transient activation, so a
  // browser with a very short window can reject the share; the download below
  // is the fallback and the user attaches the file by hand.
  if (navigator.canShare && navigator.canShare({ files: [file] })) {
    try {
      await navigator.share({ files: [file], text: `${CAPTION}\nhttps://${CARD_URL}` });
      return;
    } catch (err) {
      if (err.name === 'AbortError') return;
    }
  }

  const href = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = href;
  a.download = file.name;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10000);
}

function answer(item, chosenText, scopeLabel) {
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

  const share = document.createElement('button');
  share.type = 'button';
  share.className = 'share';
  share.textContent = 'Bagikan hasil';
  share.addEventListener('click', () => shareCard({
    scope: scopeLabel,
    n: dayNumber(day),
    // One question a day, so the score is out of one; the card says so plainly
    // rather than pretending to a set that does not exist yet.
    score: `${correct ? 1 : 0}/1`,
    streak: streak.count,
    options: [item.correct_continuation, ...item.distractors.map((x) => x.text)]
      .map((text) => ({ text, right: text === item.correct_continuation })),
  }));
  box.append(share);

  show(box, true);
  // The two foot notes describe the streak and the offline scope; they belong
  // beside the result, and on the question state they cost the options a line.
  for (const n of document.querySelectorAll('.foot .note')) show(n, true);
  renderStreak(streak.count, streak.reset);
  setReport(item, chosenText);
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
      answer(item, options[idx], scopeLabel);
    });
    li.append(btn);
    list.append(li);
  }
  show(el('answers'), true);
  setReport(item, '');
}

async function getJSON(url) {
  const res = await fetch(url, { cache: 'default' });
  if (!res.ok) throw new Error(`${url} ${res.status}`);
  return res.json();
}

async function boot() {
  const params = new URLSearchParams(location.search);
  // Wired before the fetch so the entry still works when the data cannot load;
  // the scope is corrected below as soon as it is validated.
  el('suggest').href = suggestHref('Juz 30');
  let index;
  try {
    index = await getJSON('data/index.json');
  } catch {
    fail('Tidak bisa memuat data. Sambungkan internet sekali, lalu buka lagi.');
    return;
  }
  // The landing lede has done its job for the crawler; on a 360 dp screen it
  // costs the options a line, so it goes as soon as the challenge renders.
  show(el('lede'), false);

  const scope = index.shards[params.get('scope')] ? params.get('scope') : index.precache[0];
  const scopeLabel = scope === 'juz30' ? 'Juz 30' : scope;
  el('suggest').href = suggestHref(scopeLabel);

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
    answer(item, saved.choice, scopeLabel);
  } else {
    renderQuestion(item, fragment, scopeLabel);
  }
}

if ('serviceWorker' in navigator) {
  addEventListener('load', () => navigator.serviceWorker.register('sw.js').catch(() => {}));
}

boot();
