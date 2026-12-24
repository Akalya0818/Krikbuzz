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

// --- Module 24: Opt-in Web Push Notification Handling ---
const SAFE_MATCH_ID_RE = /^[a-zA-Z0-9_-]{1,64}$/;

self.addEventListener("push", (event) => {
  if (!event.data) return;
  let payload;
  try {
    payload = event.data.json();
  } catch {
    return;
  }
  if (!payload || typeof payload !== "object") return;
  const title = typeof payload.title === "string" ? payload.title.slice(0, 80) : "KrikBuzz Live";
  const body = typeof payload.body === "string" ? payload.body.slice(0, 160) : "";
  const matchId =
    typeof payload.matchId === "string" && SAFE_MATCH_ID_RE.test(payload.matchId)
      ? payload.matchId
      : "demo";

  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: "/icons/icon-192.png",
      badge: "/icons/icon-192.png",
      tag: `krikbuzz-${matchId}`,
      data: { matchId },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const rawMatchId = event.notification && event.notification.data && event.notification.data.matchId;
  // Strictly restrict navigation to validated same-origin match routes (never arbitrary URLs).
  const safePath =
    typeof rawMatchId === "string" && SAFE_MATCH_ID_RE.test(rawMatchId)
      ? `/matches/${rawMatchId}`
      : "/matches";
  const targetUrl = new URL(safePath, self.location.origin).href;

  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windowClients) => {
      for (const client of windowClients) {
        if (client.url.startsWith(self.location.origin) && "focus" in client) {
          if ("navigate" in client) {
            client.navigate(targetUrl).catch(() => undefined);
          }
          return client.focus();
        }
      }
      return self.clients.openWindow(targetUrl);
    }),
  );
});
