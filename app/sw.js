'use strict';

// The precached copy is the one scope that must work offline (dataset-contract
// §4). The list comes from index.json at install time, never from a constant
// here, so a dataset publish decides what ships offline. Every URL is absolute
// because a deep path such as /juz/29 resolves relative ones against /juz/.
const SHELL = ['/', '/index.html', '/app.css', '/core.js', '/surahs.js', '/app.js',
  '/manifest.webmanifest', '/fonts/amiri-quran-subset.woff2', '/data/index.json'];

// Code, not data. These are small and must-revalidate, so a returning user gets
// a deploy's fix on the next online load; the cache is only the offline copy.
// Cache-first here pinned every client to whichever app.js its first visit
// cached, because the cache name follows dataset_version and a code-only
// publish does not change it. data/ and the font stay cache-first: they are
// immutable per version and their consistency with the shard is the point.
const CODE = new Set(['', 'index.html', 'app.css', 'core.js', 'surahs.js', 'app.js', 'manifest.webmanifest']);

const META = 'sambung-meta';

// Which cache is current is recorded by install, because activate runs in a
// worker that may have restarted and no longer remembers it. `caches.keys()`
// is unordered, so "keep the last one" is not a rule at all (RAID M4 §1.9).
async function currentCache() {
  const version = await (await caches.open(META))
    .match(new Request('/__version'))
    .then((r) => (r ? r.text() : null))
    .catch(() => null);
  return version ? `sambung-${version}` : null;
}

async function openCache() {
  const wanted = await currentCache();
  // create it if missing: after adopt() the META name is the current version
  // and the cache may not exist until the first shard lands in it.
  if (wanted) return caches.open(wanted);
  const keys = (await caches.keys()).filter((k) => k.startsWith('sambung-') && k !== META);
  return caches.open(keys[0] || 'sambung');
}

// The shell plus the precached scope, for a version's cache. `index` is the
// parsed manifest: precache comes from it, never from a constant here.
async function seed(version, index) {
  const cache = await caches.open(`sambung-${version}`);
  await cache.addAll(SHELL);
  await Promise.allSettled(index.precache.flatMap((scope) => [
    cache.add(`/data/${scope}.json`),
    cache.add(`/data/frag/${scope}.json`),
  ]));
}

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    // no-store: /data/* is served with max-age=600, so a plain fetch can hand
    // install a dataset a minute older than the one on the wire.
    const index = await fetch('/data/index.json', { cache: 'no-store' }).then((r) => r.json());
    await seed(index.dataset_version, index);
    await (await caches.open(META))
      .put(new Request('/__version'), new Response(index.dataset_version));
    self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    // Delete by name: every dataset cache except the one just installed goes,
    // so a device that was offline across a publish cannot keep serving it.
    const wanted = await currentCache();
    if (wanted) {
      const stale = (await caches.keys()).filter(
        (k) => k.startsWith('sambung-') && k !== META && k !== wanted,
      );
      await Promise.all(stale.map((k) => caches.delete(k)));
    }
    await self.clients.claim();
  })());
});

// A data-only publish ships no new sw.js, so nothing would install a cache for
// it. The index is therefore the one data file that goes to the network first,
// and when the served dataset_version differs from META the worker adopts it:
// the next shard read misses the new cache, comes from the network, and the
// stale dataset cache goes. Without this a returned device would run the new
// index against the previous version's shards.
async function adopt(res) {
  const index = await res.clone().json();
  const version = index.dataset_version;
  if (version && `sambung-${version}` !== (await currentCache())) {
    await (await caches.open(META)).put(new Request('/__version'), new Response(version));
    const want = `sambung-${version}`;
    const stale = (await caches.keys()).filter(
      (k) => k.startsWith('sambung-') && k !== META && k !== want,
    );
    await Promise.all(stale.map((k) => caches.delete(k)));
    // the shell must be back in the new cache before the next offline load
    await seed(version, index).catch(() => {});
  }
  await (await openCache()).put('/data/index.json', res.clone());
  return res;
}

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;

  const key = new URL(req.url).pathname.replace(/^\/+/, '');

  event.respondWith((async () => {
    const cache = await openCache();

    if (new URL(req.url).pathname === '/data/index.json') {
      try {
        return await adopt(await fetch(req.url, { cache: 'no-store' }));
      } catch (err) {
        const cached = await cache.match('/data/index.json');
        if (cached) return cached;
        throw err;
      }
    }

    if (req.mode === 'navigate' || CODE.has(key)) {
      try {
        const res = await fetch(req);
        if (res.ok) (await openCache()).put(req, res.clone());
        return res;
      } catch (err) {
        const cached = (await cache.match(req, { ignoreSearch: true }))
          || (req.mode === 'navigate' && await cache.match('/index.html'));
        if (cached) return cached;
        throw err;
      }
    }

    const cached = await cache.match(req, { ignoreSearch: true });
    if (cached) return cached;
    try {
      const res = await fetch(req);
      if (res.ok) (await openCache()).put(req, res.clone());
      return res;
    } catch (err) {
      if (req.mode === 'navigate') {
        const shell = await cache.match('/index.html');
        if (shell) return shell;
      }
      throw err;
    }
  })());
});
