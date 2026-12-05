// 会话详情：轮询会话状态 + 执行 action（选 action / 参数表单 / 结果）+ 执行历史 + 产出数据 + 关闭
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { fmtDate, fmtTime, fmtUptime, relTime } from "../lib/format";
import { platformMeta } from "../lib/platforms";
import { typeMeta } from "../lib/resourceTypes";
import { Badge, ModeBadge, Empty, Loading, ErrorState, SessionId, copyText } from "../components/ui";
import { RunsTable } from "../components/RunsTable";
import { ParamForm, paramDefaults, buildParams, missingRequired, FormState } from "../components/ParamForm";
import { useToast } from "../components/Toast";
import { IconBack, IconPlay, IconRefresh } from "../components/icons";
import type { Paged, ResourceSummary } from "../api/types";

const firstLine = (s: string | null | undefined, cap = 120) => {
  const line = (s || "").split("\n")[0].trim();
  return line.length > cap ? line.slice(0, cap) + "…" : line;
};

/** 产出数据卡：该会话建档/触达的资源（session 归属查询落库数据，重启不丢） */
function ProducedCard({ data, sid }: { data: Paged<ResourceSummary> | null; sid: string }) {
  const nav = useNavigate();
  const items = data?.items ?? [];
  const created = items.filter(r => r.first_session_id === sid).length;
  const rest = items.length - created;
  const open = (pk: number) => nav(`/resources/${pk}`);
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">产出数据{data && items.length > 0 ? ` · ${data.total} 条` : ""}</div>
          <div className="card-hint">该会话建档或触达的资源 · 点击行进资源详情</div>
        </div>
        <div className="topbar-actions">
          {data && created > 0 && <Badge tone="run">建档 {created}</Badge>}
          {rest > 0 && <Badge tone="off">更新/触达 {rest}</Badge>}
        </div>
      </div>
      <div style={{ padding: "12px 20px 16px" }}>
        {!data ? <Loading />
          : items.length === 0 ? <Empty>该会话没有产出数据（抓取失败或全部跳过）</Empty>
          : (
            <>
              <div className="res-list">
                {items.map(r => {
                  const p = platformMeta(r.platform);
                  const t = typeMeta(r.resource_type);
                  return (
                    <div className="res-row" key={r.pk} role="link" tabIndex={0}
                         onClick={() => open(r.pk)}
                         onKeyDown={e => { if (e.key === "Enter") open(r.pk); }}>
                      <span className="pmark" title={p.label}
                            style={{ width: 26, height: 26, borderRadius: 7, background: p.color, fontSize: 13 }}>
                        {p.mark}
                      </span>
                      <div className="res-main">
                        <div className="res-meta">
                          <span className="badge ghost">{t.label}</span>
                          {r.first_session_id === sid
                            ? <span className="badge run" title="该会话首次建档入库">建档</span>
                            : r.first_session_id
                              ? <span className="badge off" title="建档于其他会话，该会话重新捕获更新">更新</span>
                              : <span className="badge off" title="老数据无建档归属记录，该会话捕获过">触达</span>}
                          {r.capture_count > 1 && <span>· 捕获 {r.capture_count} 次</span>}
                        </div>
                        <div className="res-content">{firstLine(r.content || r.description || r.id)}</div>
                      </div>
                      <div className="res-side">
                        <div className="res-time">{relTime(r.first_seen_at)}</div>
                      </div>
                    </div>
                  );
                })}
              </div>
              {data.total > items.length && (
                <div className="card-hint" style={{ marginTop: 8 }}>共 {data.total} 条，仅显示最近 {items.length} 条</div>
              )}
            </>
          )}
      </div>
    </div>
  );
}

export function SessionDetail() {
  const { sid } = useParams();
  const { showToast } = useToast();
  const sess = usePoll(() => api.session(sid!), [sid], 3000);
  const actors = useApi(() => api.actors(), []);
  const closed = sess.error instanceof ApiError && sess.error.status === 410;
  const gone = sess.error instanceof ApiError && sess.error.status === 404;

  const actorInfo = actors.data?.actors.find(a => a.name === sess.data?.actor) ?? null;

  // invoke 表单状态
  const [actionName, setActionName] = useState("");
  const [form, setForm] = useState<FormState>({});
  const [invoking, setInvoking] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  const runs = useApi(
    () => (sid ? api.actionsLog({ session_id: sid, limit: 200 }) : Promise.resolve(null)),
    [sid, sess.data?.actions_done.length],
  );

  // 产出数据：session 归属查询（建档 first_session_id / 触达 last_session_id），落库数据重启不丢
  const produced = useApi(
    () => (sid ? api.resources({ session: sid, sort: "last_seen", limit: 200 }) : Promise.resolve(null)),
    [sid, sess.data?.actions_done.length],
  );

  const action = actorInfo?.actions.find(a => a.name === actionName) ?? null;
  const specs = action?.params?.params ?? [];
  const missing = missingRequired(specs, form);

  const resetForm = (name?: string) => {
    const a = actorInfo?.actions.find(x => x.name === (name ?? actionName));
    setForm(paramDefaults(a?.params?.params ?? []));
  };

  const pickAction = (name: string) => {
    setActionName(name);
    resetForm(name);
    setResult(null);
  };

  // actor 信息加载后自动预选第一个 action，参数表单即刻可见（多数 actor 只有 1-2 个 action）
  useEffect(() => {
    if (!actionName && actorInfo?.actions.length) pickAction(actorInfo.actions[0].name);
  }, [actorInfo, actionName]);

  const invoke = async () => {
    if (!sid || !actionName) return;
    setInvoking(true);
    try {
      const res = await api.invoke(sid, actionName, buildParams(specs, form));
      setResult(JSON.stringify(res, null, 2));
      if (res?.status === "error") showToast("action 执行了但抓取失败（业务错误，详见结果）");
      else showToast(`${actionName} 执行成功`);
      runs.reload();
    } catch (e) {
      setResult(String(e instanceof ApiError ? e.message : e));
    }
    setInvoking(false);
  };

  const closeSession = async () => {
    if (!sid) return;
    try {
      await api.closeSession(sid);
      showToast("会话已关闭 · profile 已释放");
      sess.reload();
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : String(e));
    }
  };

  const buildCurl = () => {
    const body = JSON.stringify({ params: buildParams(specs, form) });
    return `curl -X POST http://127.0.0.1:7666/api/sessions/${sid}/actions/${actionName || "{action}"} \\\n  -H "Content-Type: application/json" \\\n  -d '${body}'`;
  };

  // 会话不在内存（已关闭 tombstone 410 / 重启失效 404 / 从未存在）：
  // 统一只读历史视图——产出数据与执行历史都来自落库，不受会话内存影响
  const hist = closed || gone;
  if (hist) {
    const items = runs.data?.items ?? [];
    const actor = items[0]?.actor;
    const totalAdded = items.reduce((n, r) => n + (r.added ?? 0), 0);
    const errCount = items.filter(r => r.status === "error").length;
    return (
      <div className="view-wrap fade-in" data-screen-label="会话详情">
        <div className="topbar">
          <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
            <Link to="/sessions" className="btn ghost" style={{ display: "inline-flex", alignItems: "center", gap: 5, flex: "none" }}>
              <IconBack size={14} />会话
            </Link>
            {actor && <span className="mono" style={{ fontWeight: 650, fontSize: 14 }}>{actor}</span>}
            <Badge tone="off">{closed ? "已关闭" : "历史会话"}</Badge>
          </div>
          <div className="topbar-actions"><SessionId sid={sid!} /></div>
        </div>

        <div className="card" style={{ marginBottom: 14 }}>
          <Empty>
            {closed
              ? "该会话已关闭（tombstone）· 下方为落库的产出数据与执行历史"
              : "活跃会话已失效（服务器重启，会话不持久化）· 下方为落库的产出数据与执行历史"}
          </Empty>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: 14 }}>
          <ProducedCard data={produced.data} sid={sid!} />
          <div className="card">
            <div className="card-head">
              <div>
                <div className="card-title">执行历史{items.length > 0 ? ` · ${items.length} 轮` : ""}</div>
                <div className="card-hint">来自 action_runs（按 session_id 检索，只读）</div>
              </div>
              <div className="topbar-actions">
                <Badge tone="run">入库 +{totalAdded}</Badge>
                {errCount > 0 && <Badge tone="off">{errCount} 次失败</Badge>}
              </div>
            </div>
            <div style={{ padding: "0 20px 16px" }}>
              {runs.data
                ? items.length > 0 ? <RunsTable runs={items} compact /> : <Empty>没有找到该会话的执行记录</Empty>
                : <Loading />}
            </div>
          </div>
        </div>
      </div>
    );
  }
  if (sess.error) {
    return <div className="view-wrap fade-in" data-screen-label="会话详情"><div className="card"><ErrorState error={sess.error} onRetry={sess.reload} /></div></div>;
  }
  if (!sess.data) return <div className="view-wrap fade-in" data-screen-label="会话详情"><Loading /></div>;

  const s = sess.data;

  return (
    <div className="view-wrap fade-in" data-screen-label="会话详情">
      <div className="topbar">
        <div style={{ display: "flex", alignItems: "center", gap: 10, minWidth: 0 }}>
          <Link to="/sessions" className="btn ghost" style={{ display: "inline-flex", alignItems: "center", gap: 5, flex: "none" }}>
            <IconBack size={14} />会话
          </Link>
          {s && <>
            <span className="mono" style={{ fontWeight: 650, fontSize: 14 }}>{s.actor}</span>
            <ModeBadge mode={s.mode} />
            <Badge tone="run" pulse>{s.status}</Badge>
          </>}
        </div>
        <div className="topbar-actions" style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {s && <SessionId sid={s.session_id} />}
          {s && <button className="btn" onClick={closeSession}>关闭会话</button>}
        </div>
      </div>

      {s && (
        <div className="detail-grid">
          <div style={{ display: "flex", flexDirection: "column", gap: 14, minWidth: 0 }}>
            <div className="card">
                <div className="card-head">
                  <div>
                    <div className="card-title">执行 action</div>
                    <div className="card-hint">POST /api/sessions/{"{sid}"}/actions/{"{action}"} · 业务失败也是 200 + status:error</div>
                  </div>
                </div>
                <div style={{ padding: "0 20px 16px" }}>
                  {actorInfo ? (
                    <>
                      <div style={{ display: "flex", gap: 8, alignItems: "center", marginTop: 4 }}>
                        <select className="select" style={{ flex: 1 }} value={actionName}
                          onChange={e => pickAction(e.target.value)}>
                          <option value="">选择 action…</option>
                          {actorInfo.actions.map(a => (
                            <option key={a.name} value={a.name}>{a.name} — {a.description}</option>
                          ))}
                        </select>
                        <button className="btn primary" disabled={!actionName || invoking || missing.length > 0} onClick={invoke}>
                          <IconPlay size={13} />{invoking ? "执行中…" : "执行"}
                        </button>
                        {missing.length > 0 && (
                          <span style={{ fontSize: 12, color: "var(--red)" }}>
                            必填参数未填：{missing.map(p => p.name).join(", ")}
                          </span>
                        )}
                      </div>
                      {action && specs.length > 0 && (
                        <ParamForm specs={specs} form={form} onChange={setForm} />
                      )}
                      {action && (action.params?.params?.length ?? 0) === 0 && (
                        <div className="card-hint" style={{ marginTop: 8 }}>该 action 无参数</div>
                      )}
                      {action && (
                        <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
                          <button className="btn ghost" onClick={() => resetForm()}>
                            <IconRefresh size={12} /> 恢复默认参数
                          </button>
                          {actionName && (
                            <button className="btn ghost" onClick={() => copyText(buildCurl(), showToast, "已复制 curl")}>
                              复制 curl
                            </button>
                          )}
                        </div>
                      )}
                      {result != null && (
                        <div style={{ marginTop: 10 }}>
                          <div className="sec-label">执行结果</div>
                          <pre className="mono" style={{ fontSize: 11.5, lineHeight: 1.6, overflow: "auto", maxHeight: 300, background: "var(--surface-2)", padding: 12, borderRadius: 8 }}>
                            {result}
                          </pre>
                        </div>
                      )}
                    </>
                  ) : <Loading />}
                </div>
              </div>

            <div className="card">
              <div className="card-head">
                <div>
                  <div className="card-title">执行历史</div>
                  <div className="card-hint">该会话的 action_runs 记录</div>
                </div>
              </div>
              <div style={{ padding: "12px 20px 16px" }}>
                {runs.data ? (
                  runs.data.items.length > 0
                    ? <RunsTable runs={runs.data.items} compact />
                    : <Empty>还没有执行过 action</Empty>
                ) : <Loading />}
              </div>
            </div>

            <ProducedCard data={produced.data} sid={sid!} />
          </div>

          <div className="rail">
            <div className="card rail-card">
              <div className="sec-label">会话信息</div>
              <div className="meta-list">
                <div className="meta-row"><span className="meta-k">能力</span><span className="meta-v mono">{s.actor}</span></div>
                <div className="meta-row"><span className="meta-k">连接</span><span className="meta-v mono">{s.profile}</span></div>
                <div className="meta-row"><span className="meta-k">模式</span><span className="meta-v">{s.mode}</span></div>
                <div className="meta-row"><span className="meta-k">创建于</span><span className="meta-v">{s.created_at ? `${fmtDate(s.created_at)} ${fmtTime(s.created_at)}` : "—"}</span></div>
                <div className="meta-row"><span className="meta-k">运行时长</span><span className="meta-v">{fmtUptime(s.uptime_seconds)}</span></div>
                {s.current_url && (
                  <div className="meta-row"><span className="meta-k">当前页面</span>
                    <span className="meta-v mono" style={{ whiteSpace: "normal", wordBreak: "break-all", fontSize: 11 }}>{s.current_url}</span>
                  </div>
                )}
                {s.error && (
                  <div className="meta-row"><span className="meta-k" style={{ color: "var(--red)" }}>错误</span>
                    <span className="meta-v" style={{ color: "var(--red)", whiteSpace: "normal", fontSize: 11 }}>{s.error}</span>
                  </div>
                )}
              </div>
            </div>
            <div className="card rail-card">
              <div className="sec-label">可用 action · {actorInfo?.actions.length ?? 0}</div>
              <div className="meta-list">
                {actorInfo?.actions.map(a => (
                  <div className="meta-row" key={a.name}>
                    <span className="meta-v mono" style={{ marginLeft: 0, textAlign: "left", flex: 1 }}>{a.name}</span>
                  </div>
                ))}
                {!actorInfo && <Loading />}
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
