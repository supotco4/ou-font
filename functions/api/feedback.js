// GET  /api/feedback  — latest public suggestions (no contact details)
// POST /api/feedback  — add a suggestion; posts with links are held back
//                      with parent_id: a reply under a suggestion (the site owner's
//                      replies, sent with x-admin-key, are marked as such)
import { json, ipHash, isAdmin } from "../_lib/util.js";

const KINDS = ["idea", "bug", "other"];
const LINKY = /(https?:\/\/|www\.|\b[a-z0-9-]+\.(com|net|org|ru|xyz|top|io|me|info|biz|link|click|site|online|shop)\b|t\.me\/|bit\.ly)/i;

export async function onRequestGet({ env }) {
  const { results } = await env.DB.prepare(
    "SELECT id, created_at, kind, message, font, reply, nickname FROM feedback WHERE status = 'public' ORDER BY id DESC LIMIT 50"
  ).all();
  const items = results || [];
  if (items.length) {
    const ids = items.map((i) => i.id);
    const { results: reps } = await env.DB.prepare(
      `SELECT id, feedback_id, created_at, message, nickname, is_admin FROM feedback_replies
       WHERE status = 'public' AND feedback_id IN (${ids.map(() => "?").join(",")}) ORDER BY id`
    ).bind(...ids).all();
    const by = {};
    (reps || []).forEach((r) => (by[r.feedback_id] = by[r.feedback_id] || []).push(r));
    items.forEach((i) => (i.replies = by[i.id] || []));
  }
  return json({ ok: true, items });
}

// nobody else may post as the site owner
const OWNER_NAMES = new Set(["ахонгор", "хонгор", "akhongor", "khongor", "ahongor", "hongor", "admin", "админ", "owner"]);
function OWNERISH_test(n) {
  const raw = String(n).toLowerCase().replace(/[^a-zа-яёөү]/g, "");
  const cyr = raw.replace(/[aoxhkpce]/g, (c) => ({ a: "а", o: "о", x: "х", h: "х", k: "к", p: "р", c: "с", e: "е" }[c])).replace(/^ак?х|^к?х/, "х");
  return OWNER_NAMES.has(raw) || OWNER_NAMES.has(cyr) || /^х[оo]нг[оo]р$/.test(cyr.replace(/n/g, "н").replace(/g/g, "г").replace(/r/g, "р"));
}
const OWNERISH = { test: OWNERISH_test };

async function addReply(request, env, body) {
  const fid = parseInt(body.parent_id, 10);
  const message = String(body.message || "").trim().slice(0, 500);
  if (!fid) return json({ ok: false, error: "bad_request" }, 400);
  if (message.length < 2) return json({ ok: false, error: "too_short" }, 400);
  const parent = await env.DB.prepare("SELECT id FROM feedback WHERE id = ? AND status = 'public'").bind(fid).first();
  if (!parent) return json({ ok: false, error: "not_found" }, 404);
  const admin = await isAdmin(request, env);
  let nickname = String(body.nickname || "").replace(/\s+/g, " ").trim().slice(0, 40) || null;
  if (admin) nickname = "А.Хонгор";
  else if (nickname && OWNERISH.test(nickname)) nickname = null;
  const ih = await ipHash(request);
  if (ih && !admin) {
    const row = await env.DB.prepare(
      "SELECT COUNT(*) AS n FROM feedback_replies WHERE ip_hash = ? AND created_at > datetime('now', '-1 hour')"
    ).bind(ih).first();
    if (row && row.n >= 8) return json({ ok: false, error: "rate_limited" }, 429);
  }
  const status = !admin && [message, nickname].some((t) => t && LINKY.test(t)) ? "held" : "public";
  const res = await env.DB.prepare(
    "INSERT INTO feedback_replies (feedback_id, message, nickname, is_admin, ip_hash, status) VALUES (?, ?, ?, ?, ?, ?)"
  ).bind(fid, message, nickname, admin ? 1 : 0, ih, status).run();
  return json({ ok: true, held: status !== "public", id: res.meta && res.meta.last_row_id });
}

export async function onRequestPost({ request, env }) {
  let body;
  try {
    body = await request.json();
  } catch {
    return json({ ok: false, error: "bad_request" }, 400);
  }
  if (body.website) return json({ ok: true, held: true }); // honeypot
  if (body.parent_id) return addReply(request, env, body);

  const message = String(body.message || "").trim().slice(0, 2000);
  if (message.length < 3) return json({ ok: false, error: "too_short" }, 400);
  const kind = KINDS.includes(body.kind) ? body.kind : "other";
  let nickname = String(body.nickname || "").replace(/\s+/g, " ").trim().slice(0, 40) || null;
  if (nickname && OWNERISH.test(nickname) && !(await isAdmin(request, env))) nickname = null;
  const font = String(body.font || "").trim().slice(0, 120) || null;
  const country = (request.cf && request.cf.country) || null;
  const ua = (request.headers.get("user-agent") || "").slice(0, 300);
  const ih = await ipHash(request);

  if (ih) {
    const row = await env.DB.prepare(
      "SELECT COUNT(*) AS n FROM feedback WHERE ip_hash = ? AND created_at > datetime('now', '-1 hour')"
    ).bind(ih).first();
    if (row && row.n >= 5) return json({ ok: false, error: "rate_limited" }, 429);
  }

  const status = [message, font, nickname].some((t) => t && LINKY.test(t)) ? "held" : "public";
  const res = await env.DB.prepare(
    "INSERT INTO feedback (kind, message, nickname, font, country, ua, ip_hash, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)"
  ).bind(kind, message, nickname, font, country, ua, ih, status).run();

  return json({ ok: true, held: status !== "public", id: res.meta && res.meta.last_row_id });
}
