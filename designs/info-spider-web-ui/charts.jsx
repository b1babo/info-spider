// ============ 图表组件（手写 SVG，浅色 SaaS 风格） ============
const { useState, useMemo, useRef } = React;

// ---------- Tooltip（fixed 定位跟随鼠标） ----------
function ChartTip({ tip }) {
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

// ---------- 迷你走势线（统计卡 / 列表行内） ----------
function Sparkline({ data, color = "var(--ink)", w = 72, h = 22, fill = true }) {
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

// ---------- 每日入库量：堆叠柱状图（近 30 天，分平台） ----------
function DailyStackChart({ series, height = 216 }) {
  const [hover, setHover] = useState(null); // {i, x, y}
  const W = 820, H = height;
  const padL = 34, padR = 8, padT = 10, padB = 26;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  const n = series.dates.length;
  const maxV = Math.max(...series.total, 3);
  const slot = innerW / n;
  const barW = Math.min(14, slot * 0.58);

  const yTicks = [0, Math.ceil(maxV / 2), maxV];
  const yScale = v => padT + innerH - (v / maxV) * innerH;

  // hover 目标列：按平台从上到下
  const stackOf = (i) => {
    let acc = 0;
    return PLATFORMS.map(p => {
      const v = series.byPlatform[p.id][i];
      const seg = { p, v, y0: acc };
      acc += v;
      return seg;
    });
  };

  const onMove = (e) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const px = ((e.clientX - rect.left) / rect.width) * W;
    const i = Math.max(0, Math.min(n - 1, Math.floor((px - padL) / slot)));
    setHover({ i, x: e.clientX, y: e.clientY });
  };

  const hv = hover ? stackOf(hover.i) : null;

  return (
    <div style={{ position: "relative" }}>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block" }}
        onMouseMove={onMove} onMouseLeave={() => setHover(null)}>
        {/* 横向网格 */}
        {yTicks.map((t, i) => (
          <g key={i}>
            <line x1={padL} x2={W - padR} y1={yScale(t)} y2={yScale(t)}
              stroke="var(--border)" strokeWidth="1" strokeDasharray={i === 0 ? "none" : "3 4"} />
            <text x={padL - 8} y={yScale(t) + 3.5} textAnchor="end" fontSize="10" fill="var(--text-3)"
              style={{ fontVariantNumeric: "tabular-nums" }}>{t}</text>
          </g>
        ))}
        {/* 柱 */}
        {series.dates.map((d, i) => {
          const cx = padL + i * slot + slot / 2;
          const x = cx - barW / 2;
          const isHover = hover && hover.i === i;
          let segs = stackOf(i).filter(s => s.v > 0);
          return (
            <g key={d}>
              {/* 命中区域 */}
              <rect x={padL + i * slot} y={padT} width={slot} height={innerH} fill={isHover ? "var(--hover)" : "transparent"} />
              {segs.length === 0 && (
                <line x1={cx} x2={cx} y1={padT + innerH} y2={padT + innerH + 3} stroke="var(--border-2)" strokeWidth="1" />
              )}
              {segs.map((s, si) => {
                const y1 = yScale(s.y0 + s.v), y2 = yScale(s.y0);
                return <rect key={si} x={x} y={y1} width={barW} height={Math.max(1.5, y2 - y1)}
                  fill={s.p.color} rx={si === segs.length - 1 ? 2 : 0}
                  opacity={hover && !isHover ? 0.35 : 1} />;
              })}
              {/* 日期标签：每 5 天 */}
              {(i % 5 === 0 || i === n - 1) && (
                <text x={cx} y={H - 8} textAnchor="middle" fontSize="10" fill="var(--text-3)">{fmtDateShort(d)}</text>
              )}
            </g>
          );
        })}
      </svg>
      {hover && hv && (
        <ChartTip tip={{
          x: hover.x, y: hover.y,
          title: fmtDate(hover.i === n - 1 ? NOW.toISOString() : series.dates[hover.i]) + " · 入库 " +
            series.total[hover.i] + " 条",
          rows: hv.filter(s => s.v > 0).map(s => ({ label: s.p.name, value: s.v + " 条", color: s.p.color })),
        }} />
      )}
    </div>
  );
}

// ---------- 资源互动历史折线图（analytics_history 的可视化） ----------
const METRIC_DEFS = [
  { key: "views", label: "浏览", color: "oklch(56% 0.14 255)" },
  { key: "likes", label: "点赞", color: "oklch(58% 0.13 155)" },
  { key: "replies", label: "回复", color: "oklch(64% 0.17 35)" },
  { key: "shares", label: "分享", color: "oklch(58% 0.11 178)" },
  { key: "bookmarks", label: "收藏", color: "oklch(55% 0.13 290)" },
];

function HistoryChart({ history, metricLabels }) {
  const avail = METRIC_DEFS.filter(m => history.some(h => (h[m.key] || 0) > 0));
  const [metric, setMetric] = useState(avail[0] ? avail[0].key : null);
  const [hover, setHover] = useState(null);

  if (!avail.length) {
    return (
      <div style={{ padding: "18px 0 8px", textAlign: "center" }}>
        <div style={{ color: "var(--text-3)", fontSize: 12.5, marginBottom: 4 }}>该资源类型不含互动数据</div>
        <div style={{ color: "var(--text-3)", fontSize: 11.5 }}>搜索结果 / 关键词类资源只记录内容与抓取历史</div>
      </div>
    );
  }
  const def = avail.find(m => m.key === metric) || avail[0];
  const label = (metricLabels && metricLabels[def.key]) || def.label;

  const W = 264, H = 150, padL = 6, padR = 6, padT = 12, padB = 20;
  const innerW = W - padL - padR, innerH = H - padT - padB;
  const vals = history.map(h => h[def.key] || 0);
  const maxV = Math.max(...vals, 1);
  const minV = Math.min(...vals);
  // y 域：从 0 或略低于 min 开始，看得出增长即可
  const y0 = minV > maxV * 0.6 ? minV - (maxV - minV) * 0.25 : 0;
  const xScale = i => padL + (i / (history.length - 1)) * innerW;
  const yScale = v => padT + innerH - ((v - y0) / (maxV - y0 || 1)) * innerH;
  const pts = vals.map((v, i) => `${xScale(i).toFixed(1)},${yScale(v).toFixed(1)}`).join(" ");

  const first = vals[0], last = vals[vals.length - 1];
  const growth = first === 0 ? null : Math.round(((last - first) / first) * 100);

  return (
    <div>
      <div style={{ display: "flex", alignItems: "baseline", justifyContent: "space-between" }}>
        <div style={{ fontSize: 21, fontWeight: 650, fontVariantNumeric: "tabular-nums", letterSpacing: "-0.01em" }}>
          {fmtNum(last)}
          {growth != null && growth !== 0 && (
            <span className={"eng-delta " + (growth > 0 ? "" : "")} style={{ color: growth > 0 ? "var(--green)" : "var(--red)", fontSize: 12.5, marginLeft: 6 }}>
              {growth > 0 ? "+" : ""}{growth}%<span style={{ color: "var(--text-3)", fontWeight: 450, marginLeft: 3 }}>较首次</span>
            </span>
          )}
        </div>
        <div style={{ fontSize: 11, color: "var(--text-3)" }}>{label} · 共 {history.length} 次抓取</div>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" style={{ display: "block", marginTop: 8 }}
        onMouseLeave={() => setHover(null)}>
        <defs>
          <linearGradient id={"hg-" + def.key} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={def.color} stopOpacity="0.16" />
            <stop offset="100%" stopColor={def.color} stopOpacity="0.02" />
          </linearGradient>
        </defs>
        {/* 网格 */}
        {[0.25, 0.5, 0.75].map(f => (
          <line key={f} x1={padL} x2={W - padR} y1={padT + innerH * f} y2={padT + innerH * f}
            stroke="var(--border)" strokeDasharray="3 4" strokeWidth="1" />
        ))}
        <polygon points={`${padL},${padT + innerH} ${pts} ${W - padR},${padT + innerH}`} fill={`url(#hg-${def.key})`} />
        <polyline points={pts} fill="none" stroke={def.color} strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        {/* 命中区 + hover 点 */}
        {history.map((h, i) => (
          <g key={i}>
            <circle cx={xScale(i)} cy={yScale(vals[i])} r={hover === i ? 3.5 : 2.2} fill={def.color}
              opacity={hover == null || hover === i ? 1 : 0.5} />
            <rect x={xScale(i) - innerW / history.length / 2} y={padT} width={innerW / history.length} height={innerH}
              fill="transparent" onMouseEnter={() => setHover(i)} />
          </g>
        ))}
        {/* 首末日期 */}
        <text x={padL} y={H - 5} fontSize="9.5" fill="var(--text-3)">{fmtDateShort(history[0].t)}</text>
        <text x={W - padR} y={H - 5} fontSize="9.5" fill="var(--text-3)" textAnchor="end">{fmtDateShort(history[history.length - 1].t)}</text>
      </svg>
      {hover != null && (
        <div style={{ fontSize: 11.5, color: "var(--text-2)", marginTop: 4, fontVariantNumeric: "tabular-nums" }}>
          {fmtDate(history[hover].t)} · {label} {fmtNum(vals[hover])}
        </div>
      )}
      <div className="pill-row">
        {avail.map(m => (
          <button key={m.key} className={"pill" + (m.key === def.key ? " on" : "")} onClick={() => { setMetric(m.key); setHover(null); }}>
            {(metricLabels && metricLabels[m.key]) || m.label}
          </button>
        ))}
      </div>
    </div>
  );
}

// ---------- 平台分布横条 ----------
function HBars({ rows, total }) {
  const max = Math.max(...rows.map(r => r.value), 1);
  return (
    <div style={{ padding: "12px 20px 14px" }}>
      {rows.map(r => (
        <div className="hbar-row" key={r.id}>
          <div className="hbar-name">
            <span className="lg-dot" style={{ background: r.color }}></span>
            {r.label}
          </div>
          <div className="hbar-track">
            <div className="hbar-fill" style={{ width: (r.value / max) * 100 + "%", background: r.color }}></div>
          </div>
          <div className="hbar-val">{r.value}</div>
        </div>
      ))}
    </div>
  );
}

Object.assign(window, { ChartTip, Sparkline, DailyStackChart, HistoryChart, HBars, METRIC_DEFS });
