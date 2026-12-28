const CACHE_NAME = "specline-shell-v5";
const SHELL_URLS = [
  "/",
  "/manifest.webmanifest",
  "/icons/icon.svg",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/icons/icon-192-maskable.png",
  "/icons/icon-512-maskable.png",
];

function isBypassPath(rawPathname) {
  const pathname = rawPathname.replace(/\/+/g, "/");
  return (
    pathname === "/api" ||
    pathname.startsWith("/api/") ||
    pathname === "/mcp" ||
    pathname.startsWith("/mcp/") ||
    pathname === "/sw.js"
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(CACHE_NAME)
      .then(async (cache) => {
        await Promise.all(
          SHELL_URLS.map((url) => cache.add(new Request(url, { cache: "reload" })))
        );
        const indexResp = await cache.match("/");
        if (indexResp) {
          const html = await indexResp.text();
          const assetMatches = html.matchAll(/(?:src|href)=["'](\/assets\/[^"']+)["']/g);
          const assetUrls = Array.from(new Set(Array.from(assetMatches, (m) => m[1])));
          if (assetUrls.length > 0) {
            await cache.addAll(assetUrls);
          }
        }
      })
      .catch(() => undefined)
  );
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    Promise.all([
      caches
        .keys()
        .then((keys) =>
          Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
        ),
      self.clients.claim(),
    ])
  );
});

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  if (
    event.request.method !== "GET" ||
    url.origin !== self.location.origin ||
    isBypassPath(url.pathname)
  ) {
    return;
  }
  const isNavigate = event.request.mode === "navigate";
  event.respondWith(
    fetch(event.request, { cache: "no-cache" })
      .then((response) => {
        if (response.status === 200 && response.type === "basic") {
          const copy = response.clone();
          const cacheKey = isNavigate ? "/" : event.request;
          event.waitUntil(
            caches
              .open(CACHE_NAME)
              .then((cache) => cache.put(cacheKey, copy))
              .catch(() => undefined)
          );
        }
        return response;
      })
      .catch(async () => {
        if (isNavigate) {
          const shell = await caches.match("/");
          if (shell) return shell;
        }
        const hit = await caches.match(event.request);
        if (hit) return hit;
        return new Response("Offline", {
          status: 503,
          headers: { "Content-Type": "text/plain; charset=utf-8" },
        });
      })
  );
});
