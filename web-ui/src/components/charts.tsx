// 图表（手写 SVG，浅色 SaaS 风格；移植自原型 charts.jsx）
import { useMemo, useState } from "react";
import type { PlatformMeta } from "../lib/platforms";
import type { MetricKey } from "../lib/resourceTypes";
import type { AnalyticsSnapshot } from "../api/types";
import { fmtNum, fmtStamp } from "../lib/format";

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

// ---------- 资源增长历史折线图（analytics_history 可视化，移植设计稿 HistoryChart） ----------
// KPI 头（最新值 + 较首次涨跌%）+ 面积折线（渐变填充 + 网格 + hover 逐点）+ 指标 chips 切换

/** MetricKey → analytics_history 快照列（蛇形，均为数值列） */
const SNAP_COL: Record<MetricKey, "view_count" | "like_count" | "reply_count" | "share_count"
  | "bookmark_count" | "referenced_count" | "rank"> = {
  views: "view_count", likes: "like_count", replies: "reply_count",
  shares: "share_count", bookmarks: "bookmark_count", references: "referenced_count", rank: "rank",
};

/** 各指标折线色（设计稿 METRIC_DEFS + rank/references 补齐） */
const HIST_COLORS: Record<MetricKey, string> = {
  views: "oklch(56% 0.14 255)",
  likes: "oklch(58% 0.13 155)",
  replies: "oklch(64% 0.17 35)",
  shares: "oklch(58% 0.11 178)",
  bookmarks: "oklch(55% 0.13 290)",
  references: "oklch(70% 0.09 90)",
  rank: "oklch(66% 0.13 75)",
};

export function HistoryChart({ history, metrics }: {
  history: AnalyticsSnapshot[];
  metrics: { key: MetricKey; label: string }[];
}) {
  const [metric, setMetric] = useState<MetricKey | null>(null);
  const [hover, setHover] = useState<number | null>(null);

  // 只有快照里出现过非零值的指标才可看（全 0 的滤掉）
  const avail = metrics.filter(m => history.some(h => (h[SNAP_COL[m.key]] ?? 0) > 0));
  if (!avail.length) {
    return (
      <div style={{ padding: "18px 0 8px", textAlign: "center" }}>
        <div style={{ color: "var(--text-3)", fontSize: 12.5 }}>快照里各指标均为 0</div>
        <div style={{ color: "var(--text-3)", fontSize: 11.5, marginTop: 4 }}>重复抓取该资源后，这里会画出走势</div>
      </div>
    );
  }
  const def = avail.find(m => m.key === metric) ?? avail[0];
  const color = HIST_COLORS[def.key];
  const single = history.length === 1; // 单快照：折线退化成一个居中的点

  const W = 264, H = 150, padL = 6, padR = 6, padT = 12, padB = 20;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  const vals = history.map(h => h[SNAP_COL[def.key]] ?? 0);
  const maxV = Math.max(...vals, 1);
  const minV = Math.min(...vals);
  // y 域自适应：正序列不从 0 起步（微增长也看得清），基准压到序列下沿；
  // 含负值（指标回落 / 每日新增量为负）时下探到负区，避免画出基线外
  const y0 = minV < 0
    ? Math.min(minV - (maxV - minV) * 0.15, 0)
    : (minV > maxV * 0.6 ? minV - (maxV - minV) * 0.25 : 0);
  const xScale = (i: number) => (single ? padL + innerW / 2 : padL + (i / (history.length - 1)) * innerW);
  const yScale = (v: number) => padT + innerH - ((v - y0) / (maxV - y0 || 1)) * innerH;
  const pts = vals.map((v, i) => `${xScale(i).toFixed(1)},${yScale(v).toFixed(1)}`).join(" ");

  const first = vals[0], last = vals[vals.length - 1];
  const growth = first === 0 ? null : Math.round(((last - first) / first) * 100);

  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
        <div className="num" style={{ fontSize: 21, fontWeight: 650, letterSpacing: "-0.01em" }}>
          {fmtNum(last)}
          {growth != null && growth !== 0 && (
            <span style={{ color: growth > 0 ? "var(--green)" : "var(--red)", fontSize: 12.5, fontWeight: 550, marginLeft: 6 }}>
              {growth > 0 ? "+" : ""}{growth}%<span style={{ color: "var(--text-3)", fontWeight: 450, marginLeft: 3 }}>较首次</span>
            </span>
          )}
        </div>
        <div style={{ fontSize: 11, color: "var(--text-3)" }}>{def.label} · 共 {history.length} 次</div>
      </div>
      <svg className="hist-svg" viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block", marginTop: 8 }}
           onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id={`hg-${def.key}`} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={color} stopOpacity="0.16" />
            <stop offset="100%" stopColor={color} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {[0.25, 0.5, 0.75].map(f => (
          <line key={f} x1={padL} x2={W - padR} y1={padT + innerH * f} y2={padT + innerH * f}
                stroke="var(--border)" strokeDasharray="3 4" strokeWidth="1" />
        ))}
        {!single && (
          <>
            <polygon points={`${padL},${padT + innerH} ${pts} ${W - padR},${padT + innerH}`} fill={`url(#hg-${def.key})`} />
            <polyline points={pts} fill="none" stroke={color} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
          </>
        )}
        {history.map((_, i) => (
          <g key={i}>
            <circle cx={xScale(i)} cy={yScale(vals[i])} r={hover === i ? 3.5 : 2.2} fill={color}
                    opacity={hover == null || hover === i ? 1 : 0.5} />
            <rect x={xScale(i) - innerW / history.length / 2} y={padT} width={innerW / history.length} height={innerH}
                  fill="transparent" onMouseEnter={() => setHover(i)} />
          </g>
        ))}
        <text x={padL} y={H - 5} fontSize="9.5" fill="var(--text-3)">{fmtStamp(history[0].captured_at)}</text>
        <text x={W - padR} y={H - 5} fontSize="9.5" fill="var(--text-3)" textAnchor="end">{fmtStamp(history[history.length - 1].captured_at)}</text>
      </svg>
      {hover != null && (
        <div style={{ fontSize: 11.5, color: "var(--text-2)", marginTop: 4, fontVariantNumeric: "tabular-nums" }}>
          {fmtStamp(history[hover].captured_at)} · {def.label} {fmtNum(vals[hover])}
        </div>
      )}
      {avail.length > 1 && (
        <div className="hist-chips" style={{ marginTop: 10 }}>
          {avail.map(m => (
            <button key={m.key} className={m.key === def.key ? "hist-chip on" : "hist-chip"}
                    onClick={() => { setMetric(m.key); setHover(null); }}>{m.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}
