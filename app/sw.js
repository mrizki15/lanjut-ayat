'use strict';

// The default scope is what "works offline" protects (dataset-contract §4).
// The precache list comes from index.json, never from a constant here, so a
// dataset publish decides what ships offline.

const SHELL = ['./', 'index.html', 'app.css', 'core.js', 'app.js', 'manifest.webmanifest',
  'fonts/amiri-quran-subset.woff2', 'data/index.json'];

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

  event.respondWith((async () => {
    const cached = await caches.match(req, { ignoreSearch: true });
    if (cached) return cached;
    try {
      const res = await fetch(req);
      if (res.ok) {
        const cache = await caches.open((await caches.keys()).find((k) => k.startsWith('sambung-')) || 'sambung');
        cache.put(req, res.clone());
      }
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
