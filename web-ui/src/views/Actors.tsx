// 能力清单：左列 actor 列表，右列详情（actions + 参数）+ 运行 → RunModal
// 选中态同步到 URL（/actors/{name}），刷新/直链可定位
import { useNavigate, useParams, Navigate } from "react-router-dom";
import { useState } from "react";
import { api } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { Empty, Loading, ErrorState, ModeBadge, ParamChips } from "../components/ui";
import { RunModal } from "../components/RunModal";
import { IconBlocks, IconPlay } from "../components/icons";

export function Actors() {
  const nav = useNavigate();
  const { name } = useParams();
  const list = useApi(() => api.actors(), []);
  const profiles = usePoll(() => api.profiles(), [], 5000); // 占用状态要新鲜，供 RunModal 禁用判定
  const [running, setRunning] = useState<string | null>(null);

  if (list.error) return <div className="view-wrap fade-in" data-screen-label="能力"><div className="card"><ErrorState error={list.error} onRetry={list.reload} /></div></div>;
  if (!list.data) return <div className="view-wrap fade-in" data-screen-label="能力"><Loading /></div>;

  const actors = list.data.actors;
  // URL 里带了不存在的能力名 → 回列表页
  if (name && !actors.some(a => a.name === name)) return <Navigate to="/actors" replace />;

  const current = actors.find(a => a.name === (name ?? actors[0]?.name)) ?? null;

  return (
    <div className="view-wrap fade-in" data-screen-label="能力">
      <div className="topbar">
        <div>
          <div className="topbar-title">能力</div>
          <div className="topbar-sub">{actors.length} 个内置能力 · src/actors/ 自动发现 · 每个能力注册一组 action</div>
        </div>
      </div>

      <div style={{ display: "grid", gridTemplateColumns: "280px minmax(0,1fr)", gap: 14, alignItems: "start" }}>
        <div className="card" style={{ padding: 8 }}>
          <div className="actor-list">
            {actors.map(a => (
              <button key={a.name}
                className={"actor-item" + (current?.name === a.name ? " active" : "")}
                onClick={() => nav(`/actors/${a.name}`)}>
                <span className="a-name">{a.name}</span>
                <span className="a-desc">{a.description}</span>
                <span style={{ marginTop: 3 }}><ModeBadge mode={a.mode} /></span>
              </button>
            ))}
          </div>
        </div>

        {current && (
          <div className="card">
            <div className="card-head">
              <div>
                <div className="card-title mono">{current.name}</div>
                <div className="card-hint">{current.description} · class <span className="mono">{current.class}</span></div>
              </div>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <ModeBadge mode={current.mode} />
                <button className="btn primary" onClick={() => setRunning(current.name)}>
                  <IconPlay size={13} /> 运行
                </button>
              </div>
            </div>

            <div style={{ padding: "4px 20px 16px" }}>
              <div className="sec-label" style={{ marginTop: 8 }}>Actions · {current.actions.length} 个</div>
              <div className="action-list">
                {current.actions.map(act => (
                  <div className="action-row" key={act.name}>
                    <span className="action-name">{act.name}</span>
                    <div style={{ flex: 1, minWidth: 0 }}>
                      <div style={{ fontSize: 12.5, color: "var(--text-2)" }}>{act.description}</div>
                      {act.params?.params?.length > 0 && (
                        <div style={{ marginTop: 5 }}>
                          <ParamChips params={act.params.params} />
                          <div className="card-hint" style={{ marginTop: 4 }}>
                            {act.params.params.map(pp =>
                              `${pp.name}: ${pp.type}${pp.default !== undefined ? ` = ${JSON.stringify(pp.default)}` : ""}${pp.required ? "（必填）" : "（可选）"}`
                            ).join(" · ")}
                          </div>
                        </div>
                      )}
                    </div>
                  </div>
                ))}
              </div>
              {current.actions.length === 0 && <Empty icon={<IconBlocks size={22} />}>该能力没有注册 action</Empty>}
            </div>
          </div>
        )}
      </div>

      {running && current && (
        <RunModal
          actor={current}
          profiles={profiles.data?.profiles ?? []}
          onClose={() => setRunning(null)}
          onRun={sid => { setRunning(null); nav(`/sessions/${sid}`); }}
        />
      )}
    </div>
  );
}
