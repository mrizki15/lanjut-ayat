'use strict';

// The default scope is what "works offline" protects (dataset-contract §4).
// The precache list comes from index.json, never from a constant here, so a
// dataset publish decides what ships offline.

const SHELL = ['./', 'index.html', 'app.css', 'core.js', 'app.js', 'manifest.webmanifest',
  'fonts/amiri-quran-subset.woff2', 'data/index.json'];

// Code, not data. These five are small and must-revalidate, so a returning user
// gets a deploy's fix on the next online load; the cache is only the offline
// copy. Cache-first here pinned every client to whichever app.js its first
// visit cached, because the cache name follows dataset_version and a code-only
// publish does not change it. data/ and the font stay cache-first: they are
// immutable per version and their consistency with the shard is the point.
const CODE = new Set(['', 'index.html', 'app.css', 'core.js', 'app.js', 'manifest.webmanifest']);

self.addEventListener('install', (event) => {
  event.waitUntil((async () => {
    const index = await fetch('data/index.json').then((r) => r.json());
    const cache = await caches.open(`sambung-${index.dataset_version}`);
    await cache.addAll(SHELL);
    await Promise.allSettled(index.precache.flatMap((scope) => [
      cache.add(`data/${scope}.json`),
      cache.add(`data/frag/${scope}.json`),
    ]));
    self.skipWaiting();
  })());
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keep = (await caches.keys()).filter((k) => k.startsWith('sambung-'));
    await Promise.all(keep.slice(0, -1).map((k) => caches.delete(k)));
    await self.clients.claim();
  })());
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET' || new URL(req.url).origin !== location.origin) return;

  const key = new URL(req.url).pathname.replace(/^\/+/, '');

  event.respondWith((async () => {
    const open = async () => caches.open((await caches.keys()).find((k) => k.startsWith('sambung-')) || 'sambung');

    if (req.mode === 'navigate' || CODE.has(key)) {
      try {
        const res = await fetch(req);
        if (res.ok) (await open()).put(req, res.clone());
        return res;
      } catch (err) {
        const cached = (await caches.match(req, { ignoreSearch: true }))
          || (req.mode === 'navigate' && await caches.match('index.html'));
        if (cached) return cached;
        throw err;
      }
    }

    const cached = await caches.match(req, { ignoreSearch: true });
    if (cached) return cached;
    try {
      const res = await fetch(req);
      if (res.ok) (await open()).put(req, res.clone());
      return res;
    } catch (err) {
      if (req.mode === 'navigate') {
        const shell = await caches.match('index.html');
        if (shell) return shell;
      }
      throw err;
    }
  })());
});
