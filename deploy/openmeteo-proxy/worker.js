// Cloudflare Worker: a narrow proxy to the Open-Meteo forecast API.
//
// Why: Open-Meteo rate-limits its free API per IP, and Render's free services share
// outbound IPs, so the live app can be rate-limited by other people's traffic. Open-Meteo
// applies limits per Cloudflare account for requests coming from Workers.
//
// It only forwards GET /v1/forecast, and only with the shared secret header, so it is
// not an open proxy. Set the secret in the Worker as PROXY_TOKEN and on the backend as
// OPEN_METEO_PROXY_TOKEN (see README, "Weather proxy").

const UPSTREAM = "https://api.open-meteo.com/v1/forecast";

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== "GET" || url.pathname !== "/v1/forecast") {
      return new Response("Not found", { status: 404 });
    }
    if (!env.PROXY_TOKEN || request.headers.get("X-Proxy-Token") !== env.PROXY_TOKEN) {
      return new Response("Forbidden", { status: 403 });
    }
    const upstream = await fetch(UPSTREAM + url.search, {
      headers: { "User-Agent": "truck-weather-routing-proxy/1.0" },
    });
    return new Response(upstream.body, {
      status: upstream.status,
      headers: { "Content-Type": upstream.headers.get("Content-Type") ?? "application/json" },
    });
  },
};
