import { useEffect, useState } from "react";
import { CountUp } from "./ambient.jsx";

const R = 78, C = 2 * Math.PI * R, GAP = 26;

function lighten(hex, k = 0.45) {
  const n = parseInt(hex.slice(1), 16), c = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => Math.round(v + (255 - v) * k));
  return `rgb(${c.join(",")})`;
}

/** Glowing animated ring: gradient arcs sweep in, a comet orbits, ticks rotate, hovered slice lifts. */
export default function Donut({ data, total, centre, label, hover, onHover }) {
  const [grow, setGrow] = useState(0);
  const key = data.map((d) => Math.round(d.value)).join(",");
  useEffect(() => {
    setGrow(0);
    const t = setTimeout(() => setGrow(1), 60);
    return () => clearTimeout(t);
  }, [key]);
  let acc = 0;
  const arcs = data.map((d, i) => {
    const frac = total ? d.value / total : 0, len = Math.max(0, frac * C - GAP);
    const a = { ...d, i, len, off: -(acc + GAP / 2), mid: (acc + (frac * C) / 2) / C };
    acc += frac * C;
    return a;
  });
  return (
    <div className="donut">
      <svg viewBox="0 0 220 220">
        <defs>
          {arcs.map((a) => (
            <linearGradient key={a.i} id={`dg${a.i}`} x1="0" y1="0" x2="1" y2="1">
              <stop offset="0" stopColor={lighten(a.color)} /><stop offset="1" stopColor={a.color} />
            </linearGradient>
          ))}
          <filter id="dglow" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="5" result="b" /><feMerge><feMergeNode in="b" /><feMergeNode in="SourceGraphic" /></feMerge></filter>
          <radialGradient id="dcore"><stop offset="0" stopColor="#a855f7" stopOpacity=".45" /><stop offset=".7" stopColor="#7c3aed" stopOpacity=".08" /><stop offset="1" stopColor="#7c3aed" stopOpacity="0" /></radialGradient>
        </defs>
        <circle cx="110" cy="110" r="62" fill="url(#dcore)" className="d-core" />
        <g className="d-ticks"><circle cx="110" cy="110" r="102" fill="none" stroke="rgba(196,181,253,.35)" strokeWidth="2" strokeDasharray="1.5 8.2" /></g>
        <g className="d-ticks rev"><circle cx="110" cy="110" r="60" fill="none" stroke="rgba(196,181,253,.25)" strokeWidth="1" strokeDasharray="14 10" /></g>
        <circle cx="110" cy="110" r={R} fill="none" stroke="rgba(139,92,246,.12)" strokeWidth="20" />
        <g transform="rotate(-90 110 110)">
          {arcs.map((a) => (
            <circle key={a.i} cx="110" cy="110" r={R} fill="none" stroke={`url(#dg${a.i})`} strokeLinecap="round"
              strokeWidth={hover === a.i ? 26 : 20} filter="url(#dglow)"
              strokeDasharray={`${a.len * grow} ${C}`} strokeDashoffset={a.off}
              className={"d-arc" + (hover != null && hover !== a.i ? " dim" : "")}
              style={{ transitionDelay: `${a.i * 0.18}s` }}
              onMouseEnter={() => onHover?.(a.i)} onMouseLeave={() => onHover?.(null)} />
          ))}
        </g>
        <g className="d-comet"><circle cx="110" cy={110 - R} r="4.5" fill="#fff" filter="url(#dglow)" /><circle cx="110" cy={110 - R} r="9" fill="none" stroke="#f5d0fe" strokeOpacity=".5" className="d-comet-ring" /></g>
      </svg>
      <div className="d-centre"><div>
        <div className="big"><CountUp value={centre} /></div>
        <div className="small muted">{label}</div>
      </div></div>
    </div>
  );
}
