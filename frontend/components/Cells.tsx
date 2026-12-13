// Decorative "cell field" — the SafeSide motif: many calm cells, one coral cell found early.
export default function Cells({ className = "cells" }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 300 300" aria-hidden>
      <g fill="none" stroke="#c6a26a">
        <circle cx="90" cy="90" r="52" strokeOpacity=".35" /><circle cx="96" cy="86" r="16" stroke="#f5efe4" strokeOpacity=".35" />
        <circle cx="230" cy="70" r="34" strokeOpacity=".3" /><circle cx="60" cy="220" r="38" strokeOpacity=".28" />
        <circle cx="250" cy="210" r="46" strokeOpacity=".32" /><circle cx="256" cy="205" r="14" stroke="#f5efe4" strokeOpacity=".3" />
        <circle cx="170" cy="160" r="58" strokeDasharray="2 6" strokeOpacity=".7" />
      </g>
      <circle cx="170" cy="160" r="34" fill="#e2725b" fillOpacity=".9" />
      <circle cx="178" cy="152" r="10" fill="#0c2329" fillOpacity=".35" />
    </svg>
  );
}
