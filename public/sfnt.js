// Links marked data-sfnt download a library WOFF as TTF/OTF (see below).
(() => {
  // the library keeps fonts as WOFF (small, for the web); Windows and macOS
  // install only TTF/OTF, so a download is unpacked to TTF/OTF in the browser
  async function woffToSfnt(buf) {
    const d = new DataView(buf);
    if (d.getUint32(0) !== 0x774F4646) return null; // 'wOFF'
    const flavor = d.getUint32(4), n = d.getUint16(12);
    const recs = [];
    for (let i = 0; i < n; i++) {
      const o = 44 + i * 20;
      recs.push({ tag: d.getUint32(o), off: d.getUint32(o + 4), comp: d.getUint32(o + 8), len: d.getUint32(o + 12), sum: d.getUint32(o + 16) });
    }
    const datas = await Promise.all(recs.map(async r => {
      const raw = new Uint8Array(buf, r.off, r.comp);
      if (r.comp >= r.len) return raw.slice();
      const out = await new Response(new Blob([raw]).stream().pipeThrough(new DecompressionStream('deflate'))).arrayBuffer();
      return new Uint8Array(out);
    }));
    let es = 0; while ((2 << es) <= n) es++;
    const sr = (1 << es) * 16;
    let size = 12 + 16 * n; datas.forEach(t => size += (t.length + 3) & ~3);
    const out = new Uint8Array(size), w = new DataView(out.buffer);
    w.setUint32(0, flavor); w.setUint16(4, n); w.setUint16(6, sr); w.setUint16(8, es); w.setUint16(10, n * 16 - sr);
    let pos = 12 + 16 * n;
    recs.forEach((r, i) => {
      const o = 12 + i * 16;
      w.setUint32(o, r.tag); w.setUint32(o + 4, r.sum); w.setUint32(o + 8, pos); w.setUint32(o + 12, datas[i].length);
      out.set(datas[i], pos); pos += (datas[i].length + 3) & ~3;
    });
    return { bytes: out, ext: flavor === 0x4F54544F ? 'otf' : 'ttf' };
  }
  document.addEventListener('click', async e => {
    const a = e.target.closest && e.target.closest('a[data-sfnt]');
    if (!a || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || typeof DecompressionStream !== 'function') return;
    e.preventDefault();
    if (a.dataset.busy) return; a.dataset.busy = '1';
    try {
      const buf = await (await fetch(a.href)).arrayBuffer();
      const r = await woffToSfnt(buf);
      const blob = r ? new Blob([r.bytes], { type: 'font/' + r.ext }) : new Blob([buf], { type: 'font/woff' });
      const name = r ? a.download.replace(/\.woff2?$/i, '.' + r.ext) : a.download;
      const u = URL.createObjectURL(blob), t = document.createElement('a');
      t.href = u; t.download = name; document.body.appendChild(t); t.click(); t.remove();
      setTimeout(() => URL.revokeObjectURL(u), 4000);
    } catch (err) { location.href = a.href; }
    finally { delete a.dataset.busy; }
  });
})();
