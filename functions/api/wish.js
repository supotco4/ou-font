// Font wishes: "please make this font Mongolian".
// GET  /api/wish                       — open wishes by votes, plus recently fulfilled ones
// POST /api/wish {name, note, nickname} — add a wish (an open wish with the same name gets a vote instead)
// POST /api/wish {vote: id}             — +1 from this visitor (once per wish)
import { json, ipHash } from "../_lib/util.js";

const LINKY = /(https?:\/\/|www\.|\b[a-z0-9-]+\.(com|net|org|ru|xyz|top|io|me|info|biz|link|click|site|online|shop)\b|t\.me\/|bit\.ly)/i;
const norm = (s) => String(s || "").toLowerCase().replace(/\s+/g, " ").trim();

export async function onRequestGet({ request, env }) {
  const ih = (await ipHash(request)) || "";
  const { results } = await env.DB.prepare(
    `SELECT w.id, w.created_at, w.name, w.note, w.nickname, w.votes, w.done, w.font_id, w.done_at,
            EXISTS(SELECT 1 FROM font_wish_votes v WHERE v.wish_id = w.id AND v.ip_hash = ?) AS voted
     FROM font_wishes w WHERE w.status = 'public' AND (w.done = 0 OR w.done_at > datetime('now', '-60 days'))
     ORDER BY w.done, w.votes DESC, w.id DESC LIMIT 200`
  ).bind(ih).all();
  return json({ ok: true, items: results || [] });
}

async function vote(env, id, ih) {
  if (!ih) return false;
  const r = await env.DB.prepare("INSERT OR IGNORE INTO font_wish_votes (wish_id, ip_hash) VALUES (?, ?)").bind(id, ih).run();
  if (r.meta && r.meta.changes) {
    await env.DB.prepare("UPDATE font_wishes SET votes = votes + 1 WHERE id = ?").bind(id).run();
    return true;
  }
  return false;
}

export async function onRequestPost({ request, env }) {
  let b;
  try { b = await request.json(); } catch { return json({ ok: false, error: "bad_request" }, 400); }
  if (b.website) return json({ ok: true, held: true }); // honeypot
  const ih = await ipHash(request);

  if (b.vote) {
    const id = parseInt(b.vote, 10);
    const w = id && await env.DB.prepare("SELECT id FROM font_wishes WHERE id = ? AND status = 'public' AND done = 0").bind(id).first();
    if (!w) return json({ ok: false, error: "not_found" }, 404);
    const added = await vote(env, id, ih);
    const row = await env.DB.prepare("SELECT votes FROM font_wishes WHERE id = ?").bind(id).first();
    return json({ ok: true, added, votes: row ? row.votes : null });
  }

  const name = String(b.name || "").replace(/\s+/g, " ").trim().slice(0, 80);
  const note = String(b.note || "").trim().slice(0, 300) || null;
  const nickname = String(b.nickname || "").replace(/\s+/g, " ").trim().slice(0, 40) || null;
  if (name.length < 2) return json({ ok: false, error: "too_short" }, 400);

  // the same font asked for again: count it as a vote
  const same = await env.DB.prepare(
    "SELECT id FROM font_wishes WHERE done = 0 AND status = 'public' AND lower(trim(name)) = ?"
  ).bind(norm(name)).first();
  if (same) {
    await vote(env, same.id, ih);
    return json({ ok: true, merged: true, id: same.id });
  }
  if (ih) {
    const row = await env.DB.prepare(
      "SELECT COUNT(*) AS n FROM font_wishes WHERE ip_hash = ? AND created_at > datetime('now', '-1 hour')"
    ).bind(ih).first();
    if (row && row.n >= 5) return json({ ok: false, error: "rate_limited" }, 429);
  }
  const status = [name, note, nickname].some((t) => t && LINKY.test(t)) ? "held" : "public";
  const res = await env.DB.prepare(
    "INSERT INTO font_wishes (name, note, nickname, ip_hash, status) VALUES (?, ?, ?, ?, ?)"
  ).bind(name, note, nickname, ih, status).run();
  const id = res.meta && res.meta.last_row_id;
  if (id && ih) await env.DB.prepare("INSERT OR IGNORE INTO font_wish_votes (wish_id, ip_hash) VALUES (?, ?)").bind(id, ih).run();
  return json({ ok: true, held: status !== "public", id });
}
