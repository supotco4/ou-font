// GET /fontsan/f/:id — the library page with this font's own title and
// share preview in the HTML (for search engines and link previews); the
// page script opens the font from the path.
const esc = (s) => String(s || "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

// "StreetbrushW01-Regular Regular" → "Streetbrush W01 Regular"
function cleanName(t) {
  let n = String(t || "Фонт").replace(/[-_]+/g, " ").replace(/([a-zа-яё])([A-ZА-ЯЁ])/g, "$1 $2").replace(/\s+/g, " ").trim();
  n = n.replace(/\b(\w+)( \1\b)+/gi, "$1");
  return n.slice(0, 80) || "Фонт";
}

export async function onRequestGet({ request, env, params }) {
  const id = parseInt(params.id, 10);
  const page = await env.ASSETS.fetch(new URL("/fontsan/", request.url));
  if (!id) return page;
  let row = null;
  try {
    row = await env.DB.prepare(
      "SELECT id, title, nickname, note, changes, parent_id FROM lib_fonts WHERE id = ? AND status = 'public'"
    ).bind(id).first();
  } catch (e) {}
  if (!row) return page;
  let ch = {};
  try { ch = JSON.parse(row.changes || "{}"); } catch (e) {}
  const name = cleanName(row.title);
  const what = ch.mode === "all" ? "Ө, Ү болон бүх кирилл үсэг" : "Ө, Ү үсэг";
  const title = `${name} фонт монгол Ө Ү үсэгтэй — үнэгүй татах | Өү`;
  const desc = `${name} фонтын монгол хувилбар: ${what} нэмсэн. Үнэгүй татаж Word, Photoshop, Canva, Figma-д ашиглаарай. Оруулсан: ${row.nickname || "Нэргүй"}.${row.note ? " " + row.note : ""}`.slice(0, 300);
  const ld = { "@context": "https://schema.org", "@type": "CreativeWork", name: `${name} (монгол Ө Ү)`, description: desc,
    url: `https://ou-font.pages.dev/fontsan/f/${row.id}`, inLanguage: "mn", genre: "Font", isAccessibleForFree: true };
  const url = `https://ou-font.pages.dev/fontsan/f/${row.id}`;
  let html = await page.text();
  html = html
    .replace(/<title>[^<]*<\/title>/, `<title>${esc(title)}</title>`)
    .replace(/(<meta name="description" content=")[^"]*/, `$1${esc(desc)}`)
    .replace(/(<link rel="canonical" href=")[^"]*/, `$1${url}`)
    .replace(/(<meta property="og:title" content=")[^"]*/, `$1${esc(title)}`)
    .replace(/(<meta property="og:description" content=")[^"]*/, `$1${esc(desc)}`)
    .replace(/(<meta property="og:url" content=")[^"]*/, `$1${url}`)
    .replace("</head>", `<script type="application/ld+json">${JSON.stringify(ld).replace(/</g, "\\u003c")}</script>\n</head>`);
  return new Response(html, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "public, max-age=300" } });
}
