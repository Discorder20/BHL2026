/* Rysownik scen: deklaratywna lista prymitywów -> SVG (bez zależności, działa w przeglądarce i w node). */
(function (root, factory) {
  if (typeof module === "object" && module.exports) module.exports = factory();
  else root.Draw = factory();
})(this, function () {
  const C = { skin: "#f2d3b3", body: "#9ec5e8", legs: "#6f8fb3", red: "#e5534b", green: "#1f9d62", amber: "#e0b400", ink: "#222", gray: "#8a8a8a", blue: "#3b6aa0" };
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const col = (p, d) => C[p.kolor] || p.kolor || d;
  const pl = (pts, stroke, w) => `<polyline points="${pts.map((q) => q.join(",")).join(" ")}" fill="none" stroke="${stroke}" stroke-width="${w}" stroke-linecap="round" stroke-linejoin="round"/>`;

  const P = {
    podloga: (p) => `<line x1="10" y1="${p.y || 236}" x2="510" y2="${p.y || 236}" stroke="${C.gray}" stroke-width="3"/>`,
    lezy(p) {
      const { x, y } = p;
      let s = `<circle cx="${x}" cy="${y}" r="18" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>`;
      s += `<rect x="${x + 22}" y="${y - 18}" width="170" height="38" rx="16" fill="${C.body}" stroke="${C.ink}" stroke-width="2"/>`;
      s += p.kolano
        ? pl([[x + 192, y - 2], [x + 262, y - 58], [x + 320, y + 8]], C.legs, 22)
        : `<rect x="${x + 192}" y="${y - 10}" width="200" height="26" rx="12" fill="${C.legs}" stroke="${C.ink}" stroke-width="2"/>`;
      if (p.reka === "gora") s += pl([[x + 50, y - 12], [x + 50, y - 64], [x + 84, y - 64]], C.body, 12);
      return s;
    },
    bok(p) {
      const { x, y } = p;
      return (
        `<circle cx="${x}" cy="${y}" r="20" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>` +
        `<rect x="${x + 22}" y="${y - 16}" width="150" height="42" rx="18" fill="${C.body}" stroke="${C.ink}" stroke-width="2"/>` +
        `<rect x="${x + 168}" y="${y + 6}" width="190" height="20" rx="10" fill="${C.legs}" stroke="${C.ink}" stroke-width="2"/>` +
        pl([[x + 168, y - 10], [x + 240, y - 46], [x + 306, y + 8]], "#3b6aa0", 18) +
        pl([[x + 60, y - 10], [x + 28, y - 30], [x + 6, y - 16]], C.body, 12)
      );
    },
    ratownik(p) {
      const { x, y } = p; // y = poziom dłoni
      return (
        `<circle cx="${x}" cy="${y - 138}" r="20" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>` +
        `<line x1="${x}" y1="${y - 118}" x2="${x}" y2="${y - 90}" stroke="${C.ink}" stroke-width="3"/>` +
        `<line x1="${x - 37}" y1="${y - 90}" x2="${x + 37}" y2="${y - 90}" stroke="${C.ink}" stroke-width="10" stroke-linecap="round"/>` +
        `<line x1="${x}" y1="${y - 90}" x2="${x}" y2="${y - 2}" stroke="${C.red}" stroke-width="9" stroke-linecap="round"/>` +
        `<rect x="${x - 17}" y="${y - 6}" width="34" height="12" rx="5" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>`
      );
    },
    konczyna: (p) =>
      `<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="${p.h / 2}" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>` +
      (p.rana ? `<circle cx="${p.rana[0]}" cy="${p.rana[1]}" r="9" fill="${C.red}"/>` : ""),
    dlon: (p) => `<rect x="${p.x - 20}" y="${p.y - 8}" width="40" height="16" rx="7" fill="${C.skin}" stroke="${C.ink}" stroke-width="2"/>`,
    opatrunek: (p) =>
      `<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="4" fill="#fff" stroke="${C.ink}" stroke-width="2"/>` +
      `<path d="M${p.x + p.w / 2} ${p.y + 8} v${p.h - 16} M${p.x + 8} ${p.y + p.h / 2} h${p.w - 16}" stroke="${C.red}" stroke-width="5"/>`,
    opaska: (p) => `<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="5" fill="#333" stroke="#000" stroke-width="2"/>`,
    prost: (p) => `<rect x="${p.x}" y="${p.y}" width="${p.w}" height="${p.h}" rx="${p.r || 0}" fill="${col(p, "#ddd")}" stroke="${C.ink}" stroke-width="2"/>`,
    okrag: (p) => `<circle cx="${p.x}" cy="${p.y}" r="${p.r || 30}" fill="none" stroke="${col(p, C.amber)}" stroke-width="4" stroke-dasharray="8 6"/>`,
    strzalka(p) {
      const [x1, y1] = p.od, [x2, y2] = p.do, a = Math.atan2(y2 - y1, x2 - x1), c = col(p, C.green);
      const h = (d) => [x2 - 14 * Math.cos(a + d), y2 - 14 * Math.sin(a + d)].map((v) => v.toFixed(1)).join(",");
      return `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${c}" stroke-width="4" stroke-linecap="round"/><polygon points="${x2},${y2} ${h(0.45)} ${h(-0.45)}" fill="${c}"/>`;
    },
    tekst: (p) =>
      String(p.tresc).split("\n").map((ln, i) =>
        `<text x="${p.x}" y="${p.y + i * (p.rozmiar || 18) * 1.25}" font-size="${p.rozmiar || 18}" fill="${col(p, C.ink)}" text-anchor="${p.kotwica || "start"}" font-weight="${p.gruby ? 700 : 400}">${esc(ln)}</text>`).join(""),
    ikona(p) {
      const { x, y } = p;
      if (p.nazwa === "telefon")
        return `<rect x="${x - 24}" y="${y - 40}" width="48" height="80" rx="9" fill="#222"/><rect x="${x - 19}" y="${y - 30}" width="38" height="52" rx="3" fill="#cfe8ff"/><text x="${x}" y="${y + 2}" font-size="17" font-weight="700" text-anchor="middle" fill="#c00">112</text><circle cx="${x}" cy="${y + 31}" r="4" fill="#777"/>`;
      if (p.nazwa === "aed")
        return `<rect x="${x - 42}" y="${y - 30}" width="84" height="60" rx="9" fill="${C.green}" stroke="#0b5" stroke-width="2"/><polygon points="${x + 6},${y - 22} ${x - 12},${y + 3} ${x - 1},${y + 3} ${x - 6},${y + 22} ${x + 14},${y - 4} ${x + 2},${y - 4}" fill="#fff"/><text x="${x}" y="${y + 44}" font-size="13" font-weight="700" text-anchor="middle" fill="${C.green}">AED</text>`;
      if (p.nazwa === "zegar")
        return `<circle cx="${x}" cy="${y}" r="30" fill="#fff" stroke="${C.ink}" stroke-width="3"/><line x1="${x}" y1="${y}" x2="${x}" y2="${y - 20}" stroke="${C.ink}" stroke-width="3"/><line x1="${x}" y1="${y}" x2="${x + 14}" y2="${y + 6}" stroke="${C.red}" stroke-width="3"/>`;
      return "";
    },
  };

  function renderScene(prims, opts) {
    const w = (opts && opts.w) || 520, h = (opts && opts.h) || 300;
    const body = (prims || []).map((p) => (P[p.t] ? P[p.t](p) : "")).join("");
    return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${w} ${h}" font-family="sans-serif"><rect width="${w}" height="${h}" rx="14" fill="#f7f7f2"/>${body}</svg>`;
  }
  return { renderScene, PRIMITIVES: Object.keys(P) };
});
