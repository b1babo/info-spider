// 图表（手写 SVG，浅色 SaaS 风格；移植自原型 charts.jsx）
import { useMemo, useState } from "react";
import type { PlatformMeta } from "../lib/platforms";
import { fmtNum } from "../lib/format";

interface Tip {
  x: number; y: number; title: string;
  rows: { color: string; label: string; value: string }[];
}

function ChartTip({ tip }: { tip: Tip | null }) {
  if (!tip) return null;
  const flip = tip.x > window.innerWidth - 220;
  return (
    <div className="chart-tip" style={{ left: tip.x + (flip ? -14 : 14), top: tip.y - 10, transform: flip ? "translateX(-100%)" : "none" }}>
      <div className="t-date">{tip.title}</div>
      {tip.rows.map((r, i) => (
        <div className="t-row" key={i}>
          <span className="t-dot" style={{ background: r.color }}></span>
          <span>{r.label}</span>
          <span className="t-val">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

export function Sparkline({ data, color = "var(--ink)", w = 72, h = 22, fill = true }: {
  data: number[]; color?: string; w?: number; h?: number; fill?: boolean;
}) {
  const pts = useMemo(() => {
    if (!data || data.length < 2) return "";
    const max = Math.max(...data, 1);
    const step = w / (data.length - 1);
    return data.map((v, i) => `${(i * step).toFixed(1)},${(h - 2 - (v / max) * (h - 5)).toFixed(1)}`).join(" ");
  }, [data, w, h]);
  if (!pts) return null;
  const zero = h - 2 - 0.5;
  return (
    <svg width={w} height={h} viewBox={`0 0 ${w} ${h}`} style={{ display: "block", opacity: .9 }}>
      {fill && <polygon points={`0,${zero} ${pts} ${w},${zero}`} fill={color} opacity="0.08" />}
      <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function HBars({ rows }: { rows: { label: string; value: number; color?: string }[] }) {
  const max = Math.max(...rows.map(r => r.value), 1);
  return (
    <div className="hbars">
      {rows.map(r => (
        <div className="hb-row" key={r.label}>
          <span className="hb-label">{r.label}</span>
          <div className="hb-track">
            <div className="hb-fill" style={{ width: `${(r.value / max) * 100}%`, background: r.color ?? "var(--ink)" }}></div>
          </div>
          <span className="hb-val num">{fmtNum(r.value)}</span>
        </div>
      ))}
    </div>
  );
}

export interface DailySeriesData {
  dates: string[]; // "M/D" 短标签
  titles: string[]; // 完整日期（tooltip 用）
  platforms: PlatformMeta[];
  byPlatform: Record<string, number[]>;
  total: number[];
}

export function DailyStackChart({ series, height = 216 }: { series: DailySeriesData; height?: number }) {
  const [hover, setHover] = useState<{ i: number; x: number; y: number } | null>(null);
  const W = 820, H = height;
  const padL = 34, padR = 8, padT = 10, padB = 26;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  const n = series.dates.length;
  const maxV = Math.max(...series.total, 3);
  const slot = innerW / n;
  const barW = Math.min(14, slot * 0.58);

  const yTicks = [0, Math.ceil(maxV / 2), maxV];
  const yScale = (v: number) => padT + innerH - (v / maxV) * innerH;

  const stackOf = (i: number) => {
    let acc = 0;
    return series.platforms.map(p => {
      const v = series.byPlatform[p.id]?.[i] ?? 0;
      const seg = { p, v, y0: acc };
      acc += v;
      return seg;
    });
  };

  const onMove = (e: React.MouseEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.floor((px - padL) / slot)));
    setHover({ i, x: e.clientX, y: e.clientY });
  };

  const hv = hover ? stackOf(hover.i) : null;
  const tip: Tip | null = hover
    ? {
        x: hover.x, y: hover.y, title: series.titles[hover.i],
        rows: hv!.filter(s => s.v > 0).map(s => ({
          color: s.p.color, label: s.p.label, value: String(s.v),
        })),
      }
    : null;

  return (
    <div style={{ position: "relative" }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block" }}
        onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {yTicks.map((t, i) => (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={yScale(t)} y2={yScale(t)}
              stroke="var(--border)" strokeWidth="1" strokeDasharray={i === 0 ? "none" : "3 4"} />
            <text x={padL - 8} y={yScale(t) + 3.5} textAnchor="end" fontSize="10" fill="var(--text-3)"
              style={{ fontVariantNumeric: "tabular-nums" }}>{t}</text>
          </g>
        ))}
        {series.dates.map((d, i) => {
          const cx = padL + i * slot + slot / 2;
          const x = cx - barW / 2;
          const isHover = hover && hover.i === i;
          const segs = stackOf(i).filter(s => s.v > 0);
          let y = padT + innerH;
          return (
            <g key={i}>
              <rect x={padL + i * slot} y={padT} width={slot} height={innerH} fill={isHover ? "var(--hover)" : "transparent"} />
              {segs.length === 0 && (
                <line x1={cx} x2={cx} y1={padT + innerH} y2={padT + innerH + 3} stroke="var(--border-2)" strokeWidth="1" />
              )}
              {segs.map((s, si) => {
                const h = Math.max((s.v / maxV) * innerH, 1.5);
                y -= h;
                return (
                  <rect key={si} x={x} y={y} width={barW} height={h} rx={2}
                    fill={s.p.color} opacity={hover && !isHover ? .45 : 1} />
                );
              })}
              {(i % Math.ceil(n / 8) === 0 || i === n - 1) && (
                <text x={cx} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--text-3)">{d}</text>
              )}
            </g>
          );
        })}
      </svg>
      <ChartTip tip={tip} />
    </div>
  );
}
