/* Service worker for Vegan Deals.
 * - App shell: network first (so updates show up), cache as offline fallback.
 * - deals.json: network first, cached copy when offline.
 * - Product images (other origins): cache first, capped.
 * Bump VERSION when the shell files change.
 */
const VERSION = 'v2-2026-12-15b';
const SHELL_CACHE = `vd-shell-${VERSION}`;
const DATA_CACHE = 'vd-data';
const IMG_CACHE = 'vd-img';
const IMG_LIMIT = 250;

const SHELL = [
  './',
  './index.html',
  './manifest.json',
  './icons/icon.svg',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL_CACHE).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', (event) => {
  event.waitUntil((async () => {
    const keep = new Set([SHELL_CACHE, DATA_CACHE, IMG_CACHE]);
    for (const key of await caches.keys()) if (!keep.has(key)) await caches.delete(key);
    await self.clients.claim();
  })());
});

async function networkFirst(request, cacheName, fallbackUrl) {
  const cache = await caches.open(cacheName);
  try {
    const response = await fetch(request);
    if (response.ok) cache.put(request, response.clone());
    return response;
  } catch (err) {
    const cached = await cache.match(request, { ignoreSearch: true })
      || (fallbackUrl && await caches.match(fallbackUrl));
    if (cached) return cached;
    throw err;
  }
}

async function imageCacheFirst(request) {
  const cache = await caches.open(IMG_CACHE);
  const cached = await cache.match(request);
  if (cached) return cached;
  const response = await fetch(request);
  if (response.ok || response.type === 'opaque') {
    await cache.put(request, response.clone());
    const keys = await cache.keys();
    for (const key of keys.slice(0, Math.max(0, keys.length - IMG_LIMIT))) await cache.delete(key);
  }
  return response;
}

self.addEventListener('fetch', (event) => {
  const { request } = event;
  if (request.method !== 'GET') return;
  const url = new URL(request.url);

  if (url.origin === self.location.origin) {
    if (url.pathname.endsWith('/data/deals.json')) {
      event.respondWith(networkFirst(request, DATA_CACHE));
    } else if (request.mode === 'navigate') {
      event.respondWith(networkFirst(request, SHELL_CACHE, './index.html'));
    } else {
      event.respondWith(networkFirst(request, SHELL_CACHE));
    }
  } else if (request.destination === 'image') {
    event.respondWith(imageCacheFirst(request).catch(() => Response.error()));
  }
});
