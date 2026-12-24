/* Gifted shell service worker.
   Static assets may be cached. HTML and HTMX stay network-only so
   authenticated pages, CSRF tokens, and claim secrecy never leak
   across sessions from Cache Storage. */

const CACHE = "gifted-shell-v12";
const SHELL = [
  "/manifest.webmanifest",
  "/static/gifts/app.css",
  "/static/gifts/app.js",
  "/static/gifts/htmx.min.js",
  "/static/gifts/icons/icon.svg",
  "/static/gifts/icons/icon-192.png",
  "/static/gifts/icons/icon-512.png",
  "/static/gifts/icons/apple-touch-icon.png",
];

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE).then((cache) =>
      Promise.all(
        SHELL.map((url) => cache.add(url).catch(() => undefined))
      )
    ).then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key)))
    ).then(() => self.clients.claim())
  );
});

function isHTML(request) {
  if (request.mode === "navigate") return true;
  if (request.headers.get("HX-Request") === "true") return true;
  const accept = request.headers.get("Accept") || "";
  return accept.includes("text/html");
}

function isStatic(url) {
  return (
    url.pathname.startsWith("/static/") ||
    url.pathname === "/manifest.webmanifest" ||
    url.pathname === "/sw.js"
  );
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return;

  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;

  if (isHTML(request) || !isStatic(url)) {
    event.respondWith(fetch(request));
    return;
  }

  event.respondWith(
    caches.match(request).then((cached) => {
      const fetched = fetch(request)
        .then((response) => {
          if (response && response.ok) {
            const copy = response.clone();
            caches.open(CACHE).then((cache) => cache.put(request, copy));
          }
          return response;
        })
        .catch(() => cached);
      return cached || fetched;
    })
  );
});
