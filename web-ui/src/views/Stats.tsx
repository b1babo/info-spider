// 统计：内容构成（类型/作者/标签/新鲜度）+ 能力健康度 + 增长追踪（Δ榜/每日新增互动）+ 词谱系产出力
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta, type PlatformMeta } from "../lib/platforms";
import { typeMeta } from "../lib/resourceTypes";
import { fmtNum, relTime, fmtMs } from "../lib/format";
import { Loading, ErrorState, Empty } from "../components/ui";
import { HBars, DailyStackChart, HistoryChart, type DailySeriesData } from "../components/charts";
import { IconDatabase, IconTrend } from "../components/icons";
import type { AnalyticsSnapshot, LineageItem, GrowthMover, KeywordStat } from "../api/types";

/** 发布新鲜度：稀疏 {day: n} → 近 90 天连续单序列（复用堆叠柱组件画单色直方图） */
function freshnessSeries(hist: Record<string, number>): DailySeriesData {
  const dates: string[] = [], titles: string[] = [], vals: number[] = [];
  const today = new Date();
  for (let i = 89; i >= 0; i--) {
    const d = new Date(today.getTime() - i * 86400000);
    const key = d.toISOString().slice(0, 10);
    dates.push(`${d.getUTCMonth() + 1}/${d.getUTCDate()}`);
    titles.push(key);
    vals.push(hist[key] ?? 0);
  }
  const p: PlatformMeta = { id: "_fresh", label: "发布条数", color: "var(--text-2)", mark: "#" };
  return { dates, titles, platforms: [p], byPlatform: { _fresh: vals }, total: vals };
}

/** 每日新增互动量 → HistoryChart 快照序列（likes / replies 可切换；负值即当日回落） */
function deltaHistory(daily: Record<string, { likes: number; views: number; replies: number }>): AnalyticsSnapshot[] {
  return Object.keys(daily).sort().map(d => ({
    captured_at: `${d}T00:00:00Z`, session_id: null,
    view_count: daily[d].views, like_count: daily[d].likes, reply_count: daily[d].replies,
    share_count: 0, bookmark_count: 0, referenced_count: 0, rank: 0,
  }));
}

/** 词谱系行：词文本 + 分平台堆叠色条（平台色跟实体）+ 产出总数；悬停看分平台明细 */
function LineageRow({ item }: { item: LineageItem }) {
  const segs = Object.entries(item.by_platform).sort((a, b) => b[1] - a[1]);
  return (
    <Link to={`/resources/${item.pk}`} className="wbar-row"
          title={segs.map(([s, n]) => `${platformMeta(s).label} ${n}`).join(" · ")}>
      <span className="dot" style={{ background: platformMeta(item.platform).color, flex: "none" }}></span>
      <span className="badge ghost">{typeMeta(item.resource_type).label}</span>
      <span className="wbar-word mono">{item.content || `#${item.pk}`}</span>
      <div className="wbar-bar">
        {segs.map(([s, n]) => (
          <span key={s} className="wbar-seg" style={{ flexGrow: n, background: platformMeta(s).color }}></span>
        ))}
      </div>
      <span className="num" style={{ fontWeight: 600, flex: "none" }}>{fmtNum(item.total)}</span>
    </Link>
  );
}

/** 增长最快行：内容 + Δ点赞（绿，动量）+ 当前值 */
function MoverRow({ m }: { m: GrowthMover }) {
  const p = platformMeta(m.platform);
  return (
    <Link to={`/resources/${m.pk}`} className="res-row" style={{ padding: "10px 20px", gap: 10, alignItems: "center" }}>
      <div className="res-main" style={{ display: "flex", flexDirection: "column", gap: 2, minWidth: 0 }}>
        <div style={{ fontSize: 12.5, fontWeight: 530, display: "-webkit-box", WebkitLineClamp: 1, WebkitBoxOrient: "vertical", overflow: "hidden", lineHeight: 1.5 }}>
          {m.content || `#${m.pk}`}
        </div>
        <div style={{ fontSize: 11, color: "var(--text-3)" }}>
          {m.author ? `@${m.author} · ` : ""}{p.label} · {typeMeta(m.resource_type).label}
        </div>
      </div>
      <span className="num" style={{ display: "inline-flex", alignItems: "baseline", gap: 4, fontSize: 13, fontWeight: 600, color: "var(--green)", flex: "none" }}>
        +{fmtNum(m.delta_likes)}<span style={{ fontSize: 10.5, fontWeight: 500 }}>Δ赞</span>
      </span>
      <span className="num sub" style={{ display: "inline-flex", alignItems: "baseline", gap: 4, fontSize: 11.5, flex: "none" }}>
        {fmtNum(m.likes_now)}<span style={{ fontSize: 10.5 }}>现值</span>
      </span>
    </Link>
  );
}

/** 词云：频次 → 字号（sqrt 缩放，线性会让头部独大）+ 灰度深浅（单 hue sequential，
 *  双通道编码同一 magnitude）；文字始终用文本色 token，悬停看精确次数 */
function WordCloud({ words }: { words: KeywordStat[] }) {
  const max = words[0]?.count ?? 0;
  const min = words[words.length - 1]?.count ?? 0;
  const span = Math.sqrt(max) - Math.sqrt(min);
  return (
    <div className="cloud">
      {words.map(w => {
        const t = span > 0 ? (Math.sqrt(w.count) - Math.sqrt(min)) / span : 0.5;
        return (
          <span key={w.word} className="cloud-w" title={`${w.word} × ${w.count}`}
                style={{
                  fontSize: `${(12.5 + t * 11).toFixed(1)}px`,
                  color: t > 0.66 ? "var(--text)" : t > 0.33 ? "var(--text-2)" : "var(--text-3)",
                  fontWeight: t > 0.6 ? 600 : 450,
                }}>{w.word}</span>
        );
      })}
    </div>
  );
}

export function Stats() {
  const comp = useApi(() => api.statsComposition(), []);
  const actors = useApi(() => api.statsActors(), []);
  const growth = useApi(() => api.statsGrowth(10), []);
  const lineage = useApi(() => api.statsLineage(15), []);
  const kw = useApi(() => api.statsKeywords(60), []);

  const typeRows = (comp.data?.by_type ?? []).map(t => ({ label: typeMeta(t.type).label, value: t.count }));
  const authorRows = (comp.data?.top_authors ?? []).map(a => ({ label: a.name, value: a.count }));
  const tagRows = (comp.data?.top_hashtags ?? []).map(t => ({ label: `#${t.tag}`, value: t.count }));
  const moverList = growth.data?.movers ?? [];
  const lineageList = lineage.data?.items ?? [];
  const hist = growth.data ? deltaHistory(growth.data.daily_delta) : [];

  return (
    <div className="view-wrap fade-in" data-screen-label="统计">
      <div className="topbar">
        <div>
          <div className="topbar-title">统计</div>
          <div className="topbar-sub">库的内容画像 · 能力运行健康度 · 增长追踪 · 词谱系产出力</div>
        </div>
      </div>

      {/* —— 内容构成：类型 / 作者 —— */}
      <div className="grid-3">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">类型分布</div>
              <div className="card-hint">resource_type 枚举计数</div>
            </div>
          </div>
          {comp.error ? <ErrorState error={comp.error} onRetry={comp.reload} />
            : !comp.data ? <div style={{ padding: 20 }}><Loading /></div>
            : <HBars rows={typeRows} />}
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">作者榜</div>
              <div className="card-hint">按入库条数 Top 12</div>
            </div>
          </div>
          {comp.error ? <ErrorState error={comp.error} onRetry={comp.reload} />
            : !comp.data ? <div style={{ padding: 20 }}><Loading /></div>
            : authorRows.length > 0 ? <HBars rows={authorRows} /> : <Empty>还没有带作者的资源</Empty>}
        </div>
      </div>

      {/* —— 内容构成：标签 / 发布新鲜度 —— */}
      <div className="grid-3">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">标签榜</div>
              <div className="card-hint">hashtags 词频 Top 15（平台分类 / Flair）</div>
            </div>
          </div>
          {comp.error ? <ErrorState error={comp.error} onRetry={comp.reload} />
            : !comp.data ? <div style={{ padding: 20 }}><Loading /></div>
            : tagRows.length > 0 ? <HBars rows={tagRows} /> : <Empty>还没有带标签的资源</Empty>}
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">内容新鲜度</div>
              <div className="card-hint">发布时间（resource_create_time）分布 · 近 90 天</div>
            </div>
          </div>
          <div style={{ padding: "8px 12px 6px" }}>
            {comp.error ? <div className="empty">加载失败</div>
              : !comp.data ? <Loading />
              : <DailyStackChart series={freshnessSeries(comp.data.created_hist)} />}
          </div>
        </div>
      </div>

      {/* —— 关键词分布：全库文本词频词云 —— */}
      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">关键词分布</div>
            <div className="card-hint">全库 content + description 分词计频 · 字号/深浅 = 频次 · 悬停看次数</div>
          </div>
        </div>
        {kw.error ? <ErrorState error={kw.error} onRetry={kw.reload} />
          : !kw.data ? <div style={{ padding: 20 }}><Loading /></div>
          : kw.data.items.length > 0 ? <WordCloud words={kw.data.items} />
          : <Empty icon={<IconDatabase size={26} />}>还没有可统计的文本</Empty>}
      </div>

      {/* —— 能力健康度：action_runs 按 actor 聚合 —— */}
      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">能力健康度</div>
            <div className="card-hint">action_runs 按 actor 聚合 · 去重率 = 跳过 / 抓取</div>
          </div>
        </div>
        {actors.error ? <ErrorState error={actors.error} onRetry={actors.reload} />
          : !actors.data ? <Loading />
          : actors.data.items.length === 0 ? <Empty icon={<IconDatabase size={26} />}>还没有执行记录</Empty>
          : (
            <div style={{ padding: "12px 20px 16px" }}>
              <div className="tbl-wrap">
                <table className="tbl compact">
                <thead>
                  <tr>
                    <th>能力</th>
                    <th style={{ textAlign: "right" }}>执行</th>
                    <th style={{ textAlign: "right" }}>成功率</th>
                    <th style={{ textAlign: "right" }}>平均耗时</th>
                    <th style={{ textAlign: "right" }}>抓取</th>
                    <th style={{ textAlign: "right" }}>入库</th>
                    <th style={{ textAlign: "right" }}>去重率</th>
                    <th>最近执行</th>
                  </tr>
                </thead>
                <tbody>
                  {actors.data.items.map(a => {
                    const ok = a.runs - a.errors;
                    const dedup = a.total > 0 ? Math.round((a.skipped / a.total) * 100) : 0;
                    return (
                      <tr key={a.actor}>
                        <td><span className="mono" style={{ fontSize: 11.5, fontWeight: 550 }}>{a.actor}</span></td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(a.runs)}</td>
                        <td className="num" style={{ textAlign: "right", color: a.errors > 0 ? "var(--red)" : "var(--green)" }}>
                          {Math.round((ok / a.runs) * 100)}%
                        </td>
                        <td className="sub" style={{ textAlign: "right" }}>{fmtMs(a.avg_ms)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(a.total)}</td>
                        <td className="num" style={{ textAlign: "right", fontWeight: 600 }}>+{fmtNum(a.added)}</td>
                        <td className="num sub" style={{ textAlign: "right" }}>{dedup}%</td>
                        <td className="sub">{relTime(a.last_at)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
              </div>
            </div>
          )}
      </div>

      {/* —— 增长追踪：Δ榜 + 每日新增互动 —— */}
      <div className="grid-3b">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">增长最快</div>
              <div className="card-hint">快照窗口内 Δ点赞最大 · Δ = 首尾快照差值</div>
            </div>
          </div>
          <div style={{ marginTop: 8 }}>
            {growth.error ? <ErrorState error={growth.error} onRetry={growth.reload} />
              : !growth.data ? <Loading />
              : moverList.length > 0 ? moverList.map(m => <MoverRow key={m.pk} m={m} />)
              : <Empty icon={<IconTrend size={26} />}>还没有增长中的资源 · 重复抓取同一资源后出现</Empty>}
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">每日新增互动</div>
              <div className="card-hint">全库快照相邻配对差值按天合计 · 负值即当日回落</div>
            </div>
          </div>
          <div style={{ padding: "12px 20px 16px" }}>
            {growth.error ? <div className="empty">加载失败</div>
              : !growth.data ? <Loading />
              : hist.length > 1
                ? <HistoryChart history={hist} metrics={[
                    { key: "likes", label: "点赞" }, { key: "replies", label: "回复" }, { key: "views", label: "浏览" },
                  ]} />
                : <Empty>需要至少两天的快照 · 重复抓取后出现</Empty>}
          </div>
        </div>
      </div>

      {/* —— 词谱系产出力：父资源按产出数，分平台堆叠 —— */}
      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">词谱系产出力</div>
            <div className="card-hint">产出最多的父资源（keyword / 源页 / 主帖）· 色段 = 产出所在平台 · 悬停看明细</div>
          </div>
        </div>
        {lineage.error ? <ErrorState error={lineage.error} onRetry={lineage.reload} />
          : !lineage.data ? <Loading />
          : lineageList.length > 0 ? lineageList.map(item => <LineageRow key={item.pk} item={item} />)
          : <Empty icon={<IconDatabase size={26} />}>还没有带产出的父资源</Empty>}
      </div>
    </div>
  );
}
