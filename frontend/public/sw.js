/* KrikBuzz Live Service Worker (Module 23)
 * Strict security allowlist:
 * - Caches ONLY the versioned static app shell and immutable /assets/* bundles.
 * - NEVER caches auth, tokens, POST mutations, chat, predictions, Ask AI, metrics, or /ws.
 * - Removes ONLY obsolete caches prefixed with "krikbuzz-" on activation.
 */

const CACHE_PREFIX = "krikbuzz-";
const SHELL_CACHE = "krikbuzz-shell-v1";
const ASSET_CACHE = "krikbuzz-assets-v1";

const PRECACHE_URLS = [
  "/",
  "/index.html",
  "/manifest.webmanifest",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-maskable-512.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(PRECACHE_URLS)).catch(() => undefined),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter(
              (key) =>
                key.startsWith(CACHE_PREFIX) && key !== SHELL_CACHE && key !== ASSET_CACHE,
            )
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("message", (event) => {
  if (event.data && event.data.type === "SKIP_WAITING") {
    self.skipWaiting();
  }
});

function isCacheableStaticAsset(url) {
  return (
    url.pathname.startsWith("/assets/") ||
    url.pathname.startsWith("/icons/") ||
    url.pathname === "/manifest.webmanifest"
  );
}

self.addEventListener("fetch", (event) => {
  const req = event.request;

  // Never intercept non-GET mutations or requests with Authorization credentials.
  if (req.method !== "GET" || req.headers.has("Authorization")) return;

  const url = new URL(req.url);

  // Same-origin only; never touch external fonts/CDNs, APIs, health, metrics, or WebSockets.
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws")) return;

  // Navigation requests: network-first, fall back to cached app shell offline.
  if (req.mode === "navigate") {
    event.respondWith(
      fetch(req)
        .then((res) => {
          if (res.ok && res.type === "basic") {
            const copy = res.clone();
            caches.open(SHELL_CACHE).then((c) => c.put("/index.html", copy)).catch(() => undefined);
          }
          return res;
        })
        .catch(() => caches.match("/index.html").then((cached) => cached || Response.error())),
    );
    return;
  }

  // Content-hashed static assets & icons: cache-first with safe 200 basic caching.
  if (isCacheableStaticAsset(url)) {
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((res) => {
          if (res.ok && res.type === "basic") {
            const copy = res.clone();
            caches.open(ASSET_CACHE).then((c) => c.put(req, copy)).catch(() => undefined);
          }
          return res;
        });
      }),
    );
  }
});
