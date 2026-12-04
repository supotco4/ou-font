// Public totals for the home-page counter: fonts made, people, library size.
export async function onRequestGet({ env }) {
  const r = await env.DB.prepare(
    `SELECT (SELECT count(*) FROM downloads) AS fonts,
            (SELECT count(DISTINCT ip_hash) FROM downloads) AS people,
            (SELECT count(*) FROM lib_fonts WHERE status = 'public') AS lib`
  ).first();
  return new Response(JSON.stringify(r || {}), {
    headers: {
      "content-type": "application/json; charset=utf-8",
      "cache-control": "public, max-age=300",
    },
  });
}
