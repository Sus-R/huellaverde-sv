// CDN de Huella Verde SV: Cloudflare cachea en el borde los archivos estáticos del origen (ALB en AWS).
// AWS Academy Learner Lab no permite CloudFront, así que la CDN es este Worker (huellaverde-cdn.sgvrdiin.workers.dev).
const ORIGIN = "https://huellaverde.ges-sv.xyz";

export default {
  async fetch(request) {
    const url = new URL(request.url);
    if (!url.pathname.startsWith("/static/")) {
      return new Response("CDN Huella Verde SV - Cloudflare Worker", { headers: { "content-type": "text/plain; charset=utf-8" } });
    }
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Metodo no permitido", { status: 405 });
    }
    // La query string se ignora: nadie puede saltarse la caché con ?algo=123
    // El AWS WAF bloquea peticiones sin User-Agent (regla NoUserAgent_HEADER), por eso el Worker se identifica
    const o = await fetch(ORIGIN + url.pathname, {
      method: request.method,
      headers: { "User-Agent": "HuellaVerde-CDN/1.0 (Cloudflare Worker)" },
      cf: { cacheEverything: true, cacheTtlByStatus: { "200-299": 2592000, "400-403": 0, "404": 60, "405-599": 0 } },
    });
    const res = new Response(o.body, o);
    if (o.ok) res.headers.set("Cache-Control", "public, max-age=31536000, immutable");
    res.headers.set("Access-Control-Allow-Origin", "*");
    res.headers.set("X-CDN-Cache", o.headers.get("cf-cache-status") || "NONE");
    res.headers.set("Access-Control-Expose-Headers", "X-CDN-Cache");
    return res;
  },
};
