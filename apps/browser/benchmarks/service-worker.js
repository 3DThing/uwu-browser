importScripts("/pulse.js");

const site = {"127.0.0.1": "a", "127.0.0.2": "b"}[self.location.hostname];
self.addEventListener("install", event => {
  event.waitUntil(self.skipWaiting());
});
self.addEventListener("activate", event => {
  event.waitUntil(self.clients.claim());
});
self.addEventListener("fetch", event => {
  if (event.request.method !== "GET" ||
      event.request.url !== self.location.origin + "/service-value") return;
  event.respondWith((async () => {
    await pulse("service-" + site + "-worker");
    const cache = await caches.open("uwu-e0-service");
    const response = new Response("worker-" + site, {
      headers: {"Content-Type": "text/plain", "Cache-Control": "no-store"}
    });
    await cache.put("/service-value", response.clone());
    return response;
  })());
});
