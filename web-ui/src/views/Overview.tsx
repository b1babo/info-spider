// 总览：KPI（真实 /api/stats）+ 30 天入库趋势（/api/stats/daily）+ 平台分布 + 最近执行
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta, PLATFORMS } from "../lib/platforms";
import { fmtNum } from "../lib/format";
import { StatCard, Loading, ErrorState } from "../components/ui";
import { HBars, DailyStackChart, type DailySeriesData } from "../components/charts";
import { RunsTable } from "../components/RunsTable";
import { IconDatabase, IconTrend, IconTasks, IconHeart } from "../components/icons";

export function Overview() {
  const stats = useApi(() => api.stats(), []);
  const daily = useApi(() => api.statsDaily(30), []);
  const runs = useApi(() => api.actionsLog({ limit: 8 }), []);
  const sessions = useApi(() => api.sessions(), []);

  if (stats.error) return <div className="view-wrap fade-in" data-screen-label="总览"><ErrorState error={stats.error} onRetry={stats.reload} /></div>;
  if (!stats.data) return <div className="view-wrap fade-in" data-screen-label="总览"><Loading /></div>;

  const s = stats.data;
  const delta = s.prev_week > 0 ? Math.round(((s.this_week - s.prev_week) / s.prev_week) * 100) : null;
  const activeSessions = sessions.data?.sessions.length ?? 0;
  const actorCount = Object.keys(s.by_actor).length;
  const lastRun = runs.data?.items[0];

  const series: DailySeriesData | null = daily.data ? (() => {
    const dates: string[] = [], titles: string[] = [];
    const byPlatform: Record<string, number[]> = {};
    const total: number[] = [];
    const today = new Date();
    for (let i = 29; i >= 0; i--) {
      const d = new Date(today.getTime() - i * 86400000);
      const key = d.toISOString().slice(0, 10);
      dates.push(`${d.getUTCMonth() + 1}/${d.getUTCDate()}`);
      titles.push(key);
      let sum = 0;
      for (const p of PLATFORMS) {
        const v = daily.data.daily[key]?.[p.id] ?? 0;
        (byPlatform[p.id] ??= [])[dates.length - 1] = v;
        sum += v;
      }
      total.push(sum);
    }
    // 只渲染有数据或有量的平台
    const used = PLATFORMS.filter(p => (byPlatform[p.id] ?? []).some(v => v > 0));
    return { dates, titles, platforms: used.length ? used : PLATFORMS, byPlatform, total };
  })() : null;

  const platformRows = Object.entries(s.by_platform)
    .sort((a, b) => b[1] - a[1])
    .map(([slug, value]) => {
      const p = platformMeta(slug);
      return { label: p.label, value, color: p.color };
    });

  return (
    <div className="view-wrap fade-in" data-screen-label="总览">
      <div className="topbar">
        <div>
          <div className="topbar-title">总览</div>
          <div className="topbar-sub">{actorCount} 个能力产生过数据 · {lastRun ? `最近执行 ${lastRun.actor}.${lastRun.action}` : "还没有执行记录"}</div>
        </div>
      </div>

      <div className="stat-grid">
        <StatCard label="资源总数" value={fmtNum(s.total)} icon={<IconDatabase size={14} />}
          hint={<span className="mono">{s.this_week} 本周 / {s.prev_week} 上周</span>} />
        <StatCard label="本周新增" value={fmtNum(s.this_week)}
          icon={<IconTrend size={14} />}
          hint={delta == null ? "上周无数据" : <span style={{ color: delta >= 0 ? "var(--green)" : "var(--red)" }}>{delta >= 0 ? "+" : ""}{delta}% vs 上周</span>} />
        <StatCard label="活跃会话" value={activeSessions}
          icon={<IconTasks size={14} />}
          hint={<span>共 {actorCount} 个能力可运行</span>} />
        <StatCard label="累计点赞" value={fmtNum(s.total_likes)}
          icon={<IconHeart size={14} />}
          hint={<span>今日执行 {s.runs_recent} 次</span>} />
      </div>

      <div className="grid-3">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">入库趋势</div>
              <div className="card-hint">近 30 天 · 按抓取入库时间（first_seen_at）统计</div>
            </div>
            {series && (
              <div className="legend">
                {series.platforms.slice(0, 4).map(p => (
                  <span key={p.id}><span className="lg-dot" style={{ background: p.color }}></span>{p.label}</span>
                ))}
              </div>
            )}
          </div>
          <div style={{ padding: "8px 12px 6px" }}>
            {daily.error
              ? <div className="empty">趋势数据加载失败</div>
              : series ? <DailyStackChart series={series} /> : <Loading />}
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div className="card-title">平台分布</div>
            <div className="card-hint">资源总数</div>
          </div>
          <HBars rows={platformRows} />
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <div className="card-title">最近执行</div>
            <div className="card-hint">每次 action 执行的记录 · 对应 action_runs 表</div>
          </div>
        </div>
        <div style={{ marginTop: 8 }}>
          {runs.data
            ? <RunsTable runs={runs.data.items} limit={8} />
            : <Loading />}
        </div>
      </div>
    </div>
  );
}
