async function req(path, opts = {}) {
  const r = await fetch("/api" + path, opts);
  let j = null;
  try { j = await r.json(); } catch { /* empty */ }
  if (!r.ok) {
    const d = j && j.detail;
    throw new Error(typeof d === "string" ? d : d ? JSON.stringify(d) : `${r.status} ${r.statusText}`);
  }
  return j;
}

export const api = {
  get: (p) => req(p),
  post: (p, body) => req(p, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body ?? {}) }),
  upload: (p, form) => req(p, { method: "POST", body: form }),
  del: (p) => req(p, { method: "DELETE" }),
};

export const RES = [
  { key: "food", label: "Food", unit: "rations", color: "#a855f7", perPersonDay: 1 },
  { key: "water", label: "Water", unit: "litres", color: "#3b82f6", perPersonDay: 20 },
  { key: "med", label: "Medicine", unit: "kits", color: "#e040fb", perPersonDay: 1 / 50 },
];

export const fmt = (x, d = 0) =>
  x === null || x === undefined || Number.isNaN(x) ? "–" : Number(x).toLocaleString("en-IN", { maximumFractionDigits: d, minimumFractionDigits: d });

export const short = (x) => {
  if (x === null || x === undefined) return "–";
  const a = Math.abs(x);
  if (a >= 1e7) return (x / 1e7).toFixed(2) + " Cr";
  if (a >= 1e5) return (x / 1e5).toFixed(2) + " L";
  if (a >= 1e3) return (x / 1e3).toFixed(1) + "k";
  return fmt(x, a < 10 ? 1 : 0);
};

// severity 0..1 -> deep indigo -> violet -> magenta
export function sevColor(s, max = 1) {
  const t = Math.max(0, Math.min(1, s / (max || 1)));
  const stops = [[30, 20, 90], [76, 29, 149], [139, 92, 246], [217, 70, 239], [255, 92, 170]];
  const x = t * (stops.length - 1);
  const i = Math.min(Math.floor(x), stops.length - 2);
  const f = x - i;
  const c = stops[i].map((v, k) => Math.round(v + (stops[i + 1][k] - v) * f));
  return `rgb(${c[0]},${c[1]},${c[2]})`;
}
