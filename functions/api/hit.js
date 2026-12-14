// POST /api/hit {p: path, r: referrer} — one page view, no cookies.
// Only the referring site's host is kept, never the full address.
import { ipHash } from "../_lib/util.js";

const BOT = /bot|crawl|spider|slurp|preview|headless|lighthouse|facebookexternalhit|embedly|curl|wget|python|httpclient/i;
const PATHS = /^\/(|belen\/|fontsan\/|fontsan\/f\/\d+|sanal\/|zaavar\/)$/;

export async function onRequestPost({ request, env }) {
  const done = new Response(null, { status: 204 });
  const ua = request.headers.get("user-agent") || "";
  if (!ua || BOT.test(ua)) return done;
  let b = {};
  try { b = JSON.parse(await request.text()); } catch { return done; }
  let path = String(b.p || "/").slice(0, 80);
  if (/^\/fontsan\/f\/\d+/.test(path)) path = path.replace(/^(\/fontsan\/f\/\d+).*/, "$1");
  if (!PATHS.test(path)) return done;
  let ref = null;
  try {
    const u = new URL(String(b.r || ""));
    const host = u.hostname.replace(/^www\./, "").replace(/^(m|l|lm)\.facebook\.com$/, "facebook.com");
    if (host && host !== new URL(request.url).hostname) ref = host.slice(0, 80);
  } catch {}
  const mobile = /Mobi|Android|iPhone|iPad/i.test(ua) ? 1 : 0;
  const country = (request.cf && request.cf.country) || null;
  await env.DB.prepare("INSERT INTO page_views (path, ref, ip_hash, mobile, country) VALUES (?, ?, ?, ?, ?)")
    .bind(path, ref, await ipHash(request), mobile, country).run();
  return done;
}
