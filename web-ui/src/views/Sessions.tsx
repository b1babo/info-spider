// 会话列表：4s 轮询；行点击进详情 /sessions/{sid}
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { usePoll } from "../hooks/useApi";
import { Badge, Empty, Loading, ErrorState, SessionId } from "../components/ui";
import { IconTasks, IconArrowRight } from "../components/icons";
import { fmtUptime } from "../lib/format";

export function Sessions() {
  const nav = useNavigate();
  const page = usePoll(() => api.sessions(), [], 3000);

  return (
    <div className="view-wrap fade-in" data-screen-label="会话">
      <div className="topbar">
        <div>
          <div className="topbar-title">会话</div>
          <div className="topbar-sub">actor 的一次运行实例 = actor + profile + 初始化参数 · 不持久化，重启即失效</div>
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
    </div>
  );
}
