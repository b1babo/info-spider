// 会话列表：活跃会话（4s 轮询，可操作）+ 历史会话（sessions 表落库行，只读）；行点击进详情 /sessions/{sid}
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { Badge, Empty, Loading, ErrorState, SessionId } from "../components/ui";
import { IconTasks, IconArrowRight } from "../components/icons";
import { fmtUptime, fmtDate, fmtTime } from "../lib/format";

export function Sessions() {
  const nav = useNavigate();
  const page = usePoll(() => api.sessions(), [], 3000);
  const history = useApi(() => api.sessionsHistory(100), []);

  const activeIds = new Set(page.data?.sessions.map(s => s.session_id) ?? []);
  // 历史区排除仍在活跃列表里的（它们在上表可操作）
  const historyItems = history.data?.items.filter(h => !activeIds.has(h.session_id)) ?? [];

  return (
    <div className="view-wrap fade-in" data-screen-label="会话">
      <div className="topbar">
        <div>
          <div className="topbar-title">会话</div>
          <div className="topbar-sub">actor 的一次运行实例 = actor + profile + 初始化参数 · 活跃会话内存态（重启即失效），会话记录落库 sessions 表无损</div>
        </div>
        {page.data && (
          <div className="topbar-actions">
            <Badge tone="run" pulse={page.data.sessions.length > 0}>{page.data.sessions.length} 活跃</Badge>
          </div>
        )}
      </div>

      <div className="card">
        {page.error ? <ErrorState error={page.error} onRetry={page.reload} />
          : !page.data ? <Loading />
          : page.data.sessions.length === 0 ? (
            <Empty icon={<IconTasks size={26} />}>没有活跃会话 · 去「能力」页运行一个 actor 创建会话</Empty>
          ) : (
            <div className="tbl-wrap">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Session</th><th>能力</th><th>连接</th><th>状态</th>
                    <th>目标 URL</th><th style={{ textAlign: "right" }}>已执行</th><th>运行时长</th><th></th>
                  </tr>
                </thead>
                <tbody>
                  {page.data.sessions.map(s => (
                    <tr key={s.session_id} className="rowlink" onClick={() => nav(`/sessions/${s.session_id}`)}>
                      <td onClick={e => e.stopPropagation()}><SessionId sid={s.session_id} /></td>
                      <td><span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>{s.actor}</span></td>
                      <td><span className="mono sub" style={{ fontSize: 11.5 }}>{s.profile}</span></td>
                      <td><Badge tone="run" pulse>{s.status}</Badge></td>
                      <td className="sub mono" style={{ fontSize: 11.5, maxWidth: 280, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                        {s.current_url || s.url || "—"}
                      </td>
                      <td className="num" style={{ textAlign: "right" }}>{s.actions_done.length}</td>
                      <td className="sub">{fmtUptime(s.uptime_seconds)}</td>
                      <td style={{ color: "var(--text-3)" }}><IconArrowRight size={14} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </div>

      {/* 历史会话：session 本身不持久化，但 action_runs 落库，重启后仍可查 */}
      <div className="card" style={{ marginTop: 14 }}>
        <div className="card-head">
          <div>
            <div className="card-title">历史会话</div>
            <div className="card-hint">来自 action_runs 按 session 聚合 · 服务器重启后仍在 · 点击查看执行明细</div>
          </div>
          {history.data && (
            <div className="topbar-actions">
              <Badge tone="off">{history.data.total} 个历史会话</Badge>
            </div>
          )}
        </div>
        {history.error ? <div style={{ padding: "0 20px 16px" }}><ErrorState error={history.error} onRetry={history.reload} /></div>
          : !history.data ? <Loading />
          : historyItems.length === 0 ? (
            <div style={{ padding: "0 20px 16px" }}><Empty>还没有历史记录</Empty></div>
          ) : (
            <div className="tbl-wrap">
              <table className="tbl">
                <thead>
                  <tr>
                    <th>Session</th><th>能力</th><th>连接</th><th>状态</th>
                    <th style={{ textAlign: "right" }}>执行轮次</th>
                    <th style={{ textAlign: "right" }}>抓取</th>
                    <th style={{ textAlign: "right" }}>入库</th>
                    <th style={{ textAlign: "right" }}>失败</th>
                    <th>创建时间</th><th>最近活动</th><th></th>
                  </tr>
                </thead>
                <tbody>
                  {historyItems.map(h => {
                    const created = h.created_at;
                    const lastActive = h.last_run_at || h.closed_at || h.created_at;
                    return (
                      <tr key={h.session_id} className="rowlink" onClick={() => nav(`/sessions/${h.session_id}`)}>
                        <td onClick={e => e.stopPropagation()}><SessionId sid={h.session_id} /></td>
                        <td><span className="mono" style={{ fontSize: 12, fontWeight: 600 }}>{h.actor}</span></td>
                        <td className="sub mono">{h.profile || "—"}</td>
                        <td>
                          {h.status === "error" ? <Badge tone="err">错误</Badge>
                            : h.status === "run" ? <Badge tone="run" pulse>运行中</Badge>
                            : <Badge tone="off">已关闭</Badge>}
                        </td>
                        <td className="num" style={{ textAlign: "right" }}>{h.run_count}</td>
                        <td className="num" style={{ textAlign: "right" }}>{h.total_collected}</td>
                        <td className="num" style={{ textAlign: "right", color: h.total_added > 0 ? "var(--green, var(--accent))" : undefined }}>+{h.total_added}</td>
                        <td className="num" style={{ textAlign: "right", color: h.error_count > 0 ? "var(--red)" : undefined }}>
                          {h.error_count > 0 ? h.error_count : "—"}
                        </td>
                        <td className="sub">{created ? `${fmtDate(created)} ${fmtTime(created)}` : "—"}</td>
                        <td className="sub">{lastActive ? `${fmtDate(lastActive)} ${fmtTime(lastActive)}` : "—"}</td>
                        <td style={{ color: "var(--text-3)" }}><IconArrowRight size={14} /></td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
      </div>
    </div>
  );
}
