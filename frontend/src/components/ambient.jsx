import { useEffect, useRef, useState } from "react";

const BUNDLES = [
  { g: "rb1", n: 7, gap: 14, d: (o) => `M-100 ${200 + o} C 300 ${60 + o * 1.6}, 620 ${330 + o * 0.6}, 980 ${150 + o} S 1500 ${50 + o * 1.4}, 1750 ${190 + o}` },
  { g: "rb2", n: 6, gap: 16, d: (o) => `M-100 ${740 + o} C 260 ${620 + o * 0.5}, 560 ${860 + o * 1.4}, 900 ${690 + o} S 1400 ${590 + o * 1.6}, 1750 ${710 + o}` },
  { g: "rb1", n: 4, gap: 12, d: (o) => `M600 ${-60 + o} C 820 ${120 + o}, 1180 ${40 + o * 1.5}, 1300 ${260 + o} S 1520 ${520 + o}, 1700 ${470 + o * 1.3}` },
];

/** Full-screen animated background: flowing light ribbons, drifting glow orbs and fine rain. */
export function Backdrop() {
  const drops = Array.from({ length: 46 }, (_, i) => ({
    left: (i * 37) % 100, delay: ((i * 53) % 100) / 25, dur: 0.9 + ((i * 29) % 10) / 12, h: 40 + ((i * 17) % 50), o: 0.08 + ((i * 13) % 10) / 60,
  }));
  return (
    <div className="backdrop" aria-hidden>
      <div className="orb o1" /><div className="orb o2" /><div className="orb o3" />
      <svg className="ribbons" viewBox="0 0 1600 900" preserveAspectRatio="none">
        <defs>
          <linearGradient id="rb1" x1="0" x2="1"><stop offset="0" stopColor="#7c3aed" stopOpacity="0" /><stop offset=".5" stopColor="#a855f7" stopOpacity=".95" /><stop offset="1" stopColor="#e040fb" stopOpacity="0" /></linearGradient>
          <linearGradient id="rb2" x1="0" x2="1"><stop offset="0" stopColor="#3b82f6" stopOpacity="0" /><stop offset=".55" stopColor="#8b5cf6" stopOpacity=".8" /><stop offset="1" stopColor="#c084fc" stopOpacity="0" /></linearGradient>
          <filter id="rbglow"><feGaussianBlur stdDeviation="2.5" /></filter>
        </defs>
        {BUNDLES.map((bd, k) => (
          <g key={k} className={"rb rb-" + "abc"[k]}>
            {Array.from({ length: bd.n }, (_, i) => (
              <path key={i} d={bd.d(i * bd.gap)} stroke={`url(#${bd.g})`} strokeWidth={i === 0 ? 2.4 : 0.9} fill="none"
                filter={i === 0 ? "url(#rbglow)" : undefined} opacity={1 - i / (bd.n + 1)} />
            ))}
          </g>
        ))}
      </svg>
      <div className="rain">
        {drops.map((d, i) => (
          <i key={i} style={{ left: `${d.left}%`, animationDelay: `${d.delay}s`, animationDuration: `${d.dur}s`, height: d.h, opacity: d.o }} />
        ))}
      </div>
    </div>
  );
}

/** Sidebar scene: rain over a Kerala village by the backwaters, palms swaying, lit windows, rippling flood water. */
export function SideArt() {
  return (
    <div className="side-art">
      <svg viewBox="0 0 240 200" preserveAspectRatio="xMidYMax slice">
        <defs>
          <linearGradient id="sa-sky" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#1a0b45" stopOpacity="0" /><stop offset=".55" stopColor="#3b1a7a" stopOpacity=".7" /><stop offset="1" stopColor="#6d3fc9" stopOpacity=".55" />
          </linearGradient>
          <linearGradient id="sa-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#6d3fc9" stopOpacity=".75" /><stop offset="1" stopColor="#12083a" /></linearGradient>
          <radialGradient id="sa-moon" cx=".5" cy=".5" r=".5"><stop offset="0" stopColor="#f5d0fe" stopOpacity=".5" /><stop offset="1" stopColor="#f5d0fe" stopOpacity="0" /></radialGradient>
          <linearGradient id="sa-mist" x1="0" x2="1"><stop offset="0" stopColor="#c4b5fd" stopOpacity="0" /><stop offset=".5" stopColor="#c4b5fd" stopOpacity=".18" /><stop offset="1" stopColor="#c4b5fd" stopOpacity="0" /></linearGradient>
        </defs>
        <rect width="240" height="200" fill="url(#sa-sky)" />
        <circle cx="175" cy="70" r="40" fill="url(#sa-moon)" className="sa-moon" />
        {/* far hills */}
        <path d="M0 132 C 30 112, 60 120, 90 108 S 150 100, 180 112 S 225 104, 240 110 V150 H0z" fill="#2a1466" opacity=".7" />
        <rect className="sa-mist" x="-120" y="112" width="360" height="16" fill="url(#sa-mist)" />
        {/* palms */}
        <g className="palm p1" fill="#0f0730">
          <path d="M38 152 C40 128 43 108 47 86" stroke="#0f0730" strokeWidth="3.2" fill="none" />
          <g className="fronds"><path d="M47 86 c-14-7-27-2-34 7 c11-5 23-5 34-7z M47 86 c11-11 27-11 36-4 c-13-1-25 0-36 4z M47 86 c-5-14-16-20-27-20 c9 4 18 11 27 20z M47 86 c7-13 18-18 29-16 c-11 4-20 9-29 16z M47 86 c-2 10-10 18-18 22 c6-7 12-14 18-22z" /></g>
        </g>
        <g className="palm p2" fill="#0f0730">
          <path d="M204 152 C202 132 199 116 194 98" stroke="#0f0730" strokeWidth="3" fill="none" />
          <g className="fronds"><path d="M194 98 c-13-6-24-2-31 6 c11-4 21-4 31-6z M194 98 c11-10 24-10 33-3 c-12-1-23 0-33 3z M194 98 c-3-12-13-18-23-18 c8 4 16 10 23 18z M194 98 c6-11 16-15 26-13 c-10 3-18 8-26 13z" /></g>
        </g>
        <g className="palm p3" fill="#160a3e" opacity=".85">
          <path d="M228 150 C227 138 225 128 222 118" stroke="#160a3e" strokeWidth="2.2" fill="none" />
          <g className="fronds"><path d="M222 118 c-9-4-17-1-21 4 c7-3 14-3 21-4z M222 118 c7-7 17-7 23-2 c-8-1-16 0-23 2z M222 118 c-2-8-9-12-16-12 c6 3 11 7 16 12z" /></g>
        </g>
        {/* house on stilts */}
        <g fill="#0f0730">
          <path d="M98 150 v-20 l24 -15 l24 15 v20z" />
          <path d="M92 132 l30 -20 l30 20 l-4 2 l-26 -17 l-26 17z" fill="#1c0d4d" />
          <rect x="102" y="150" width="2.2" height="10" /><rect x="139" y="150" width="2.2" height="10" />
        </g>
        <rect className="sa-win w1" x="106" y="134" width="7" height="7" rx="1" fill="#fbbf24" />
        <rect className="sa-win w2" x="130" y="134" width="7" height="7" rx="1" fill="#fbbf24" />
        {/* boat */}
        <g className="sa-boat"><path d="M150 166 q14 6 30 0 l-3 4 q-12 4 -24 0z" fill="#0f0730" /><path d="M165 166 v-10 l7 8z" fill="#2a1466" /></g>
        {/* flood water */}
        <rect y="156" width="240" height="44" fill="url(#sa-water)" />
        <g className="sa-waves" stroke="#c4b5fd" strokeOpacity=".35" strokeWidth="1" fill="none">
          <path d="M-60 166 q10 -3 20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0" />
          <path d="M-60 178 q10 -3 20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0" strokeOpacity=".2" />
          <path d="M-60 190 q10 -3 20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0 t20 0" strokeOpacity=".12" />
        </g>
        {/* reflections */}
        <rect className="sa-refl" x="106" y="162" width="7" height="14" fill="#fbbf24" opacity=".18" />
        <rect className="sa-refl" x="130" y="162" width="7" height="14" fill="#fbbf24" opacity=".18" />
      </svg>
      <div className="sa-rain">{Array.from({ length: 22 }, (_, i) => <i key={i} style={{ left: `${(i * 47) % 100}%`, animationDelay: `${((i * 31) % 20) / 20}s` }} />)}</div>
    </div>
  );
}

/** Animates the number at the start of a value ("63.5%", "40.98 L", "1,234") when it changes. */
export function CountUp({ value }) {
  const s = value == null ? "" : String(value);
  const m = s.match(/^(-?[\d,]*\.?\d+)(.*)$/);
  const target = m ? parseFloat(m[1].replace(/,/g, "")) : null;
  const dec = m && m[1].includes(".") ? m[1].split(".")[1].length : 0;
  const comma = m ? m[1].includes(",") : false;
  const [shown, setShown] = useState(target ?? 0);
  const from = useRef(0);
  useEffect(() => {
    if (target == null || !Number.isFinite(target)) return undefined;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) { setShown(target); return undefined; }
    const start = performance.now(), a = from.current, dur = 900;
    let raf;
    const tick = (now) => {
      const t = Math.min(1, (now - start) / dur), e = 1 - Math.pow(1 - t, 3);
      setShown(a + (target - a) * e);
      if (t < 1) raf = requestAnimationFrame(tick); else from.current = target;
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [target]);
  if (target == null) return s;
  const num = comma ? shown.toLocaleString("en-IN", { minimumFractionDigits: dec, maximumFractionDigits: dec }) : shown.toFixed(dec);
  return <>{num}{m[2]}</>;
}
