// 会话详情：轮询会话状态 + 执行 action（选 action / 参数表单 / 结果）+ 执行历史 + 关闭
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { fmtDate, fmtTime, fmtUptime } from "../lib/format";
import { Badge, ModeBadge, Empty, Loading, ErrorState, SessionId, copyText } from "../components/ui";
import { RunsTable } from "../components/RunsTable";
import { useToast } from "../components/Toast";
import { IconBack, IconPlay, IconRefresh } from "../components/icons";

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
  const [form, setForm] = useState<Record<string, string | boolean | undefined>>({});
  const [invoking, setInvoking] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  const runs = useApi(
    () => (sid ? api.actionsLog({ session_id: sid, limit: 200 }) : Promise.resolve(null)),
    [sid, sess.data?.actions_done.length],
  );

  const action = actorInfo?.actions.find(a => a.name === actionName) ?? null;

  // 表单值 → 请求 params：数字转 Number，空/未设置不传
  const buildParams = (): Record<string, unknown> => {
    const o: Record<string, unknown> = {};
    for (const p of action?.params?.params ?? []) {
      const v = form[p.name];
      if (v === undefined || v === "") continue;
      if (p.type === "integer" || p.type === "number") {
        const n = Number(v);
        if (!Number.isNaN(n)) o[p.name] = n;
      } else {
        o[p.name] = v;
      }
    }
    return o;
  };

  const missingRequired = (action?.params?.params ?? [])
    .filter(p => p.required && (form[p.name] === undefined || form[p.name] === ""));

  const resetForm = (name?: string) => {
    const a = actorInfo?.actions.find(x => x.name === (name ?? actionName));
    const o: Record<string, string | boolean | undefined> = {};
    for (const p of a?.params?.params ?? []) {
      if (p.default !== undefined) {
        o[p.name] = typeof p.default === "boolean" ? p.default : String(p.default);
      }
    }
    setForm(o);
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
      const res = await api.invoke(sid, actionName, buildParams());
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
    const body = JSON.stringify({ params: buildParams() });
    return `curl -X POST http://127.0.0.1:7666/api/sessions/${sid}/actions/${actionName || "{action}"} \\\n  -H "Content-Type: application/json" \\\n  -d '${body}'`;
  };

  // 会话不在内存（重启失效 / 从未存在）：action_runs 落库仍在 → 只读历史视图
  if (gone) {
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
            <Badge tone="off">历史会话</Badge>
          </div>
          <div className="topbar-actions"><SessionId sid={sid!} /></div>
        </div>

        <div className="card" style={{ marginBottom: 14 }}>
          <Empty>
            活跃会话已失效（服务器重启，会话不持久化）· 下方为落库的执行历史，采集的数据无损，可在「资源库」查看
          </Empty>
        </div>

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
    );
  }
  if (sess.error && !closed) {
    return <div className="view-wrap fade-in" data-screen-label="会话详情"><div className="card"><ErrorState error={sess.error} onRetry={sess.reload} /></div></div>;
  }
  if (!sess.data && !closed) return <div className="view-wrap fade-in" data-screen-label="会话详情"><Loading /></div>;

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
            {closed ? <Badge tone="off">已关闭</Badge> : <Badge tone="run" pulse>{s.status}</Badge>}
          </>}
          {closed && <span className="badge off">已关闭（tombstone）</span>}
        </div>
        <div className="topbar-actions" style={{ display: "flex", alignItems: "center", gap: 8 }}>
          {s && <SessionId sid={s.session_id} />}
          {s && !closed && <button className="btn" onClick={closeSession}>关闭会话</button>}
        </div>
      </div>

      {closed && (
        <div className="card" style={{ marginBottom: 14 }}>
          <Empty>该会话已关闭（保留 tombstone，再访问返回 410）· 数据已落库，可在「资源库」查看</Empty>
        </div>
      )}

      {s && (
        <div className="detail-grid">
          <div style={{ display: "flex", flexDirection: "column", gap: 14, minWidth: 0 }}>
            {!closed && (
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
                        <button className="btn primary" disabled={!actionName || invoking || missingRequired.length > 0} onClick={invoke}>
                          <IconPlay size={13} />{invoking ? "执行中…" : "执行"}
                        </button>
                        {missingRequired.length > 0 && (
                          <span style={{ fontSize: 12, color: "var(--red)" }}>
                            必填参数未填：{missingRequired.map(p => p.name).join(", ")}
                          </span>
                        )}
                      </div>
                      {action && (action.params?.params?.length ?? 0) > 0 && (
                        <div className="param-form">
                          {action.params.params.map(p => (
                            <div className="pf-row" key={p.name} title={p.description}>
                              <label className="pf-name mono">
                                {p.name}{p.required && <span className="pf-req"> *</span>}
                              </label>
                              {p.type === "boolean" ? (
                                <select className="select" style={{ flex: 1, minWidth: 0 }}
                                  value={form[p.name] === undefined ? "" : String(form[p.name])}
                                  onChange={e => setForm(f => ({ ...f, [p.name]: e.target.value === "" ? undefined : e.target.value === "true" }))}>
                                  <option value="">（默认，不传）</option>
                                  <option value="true">true</option>
                                  <option value="false">false</option>
                                </select>
                              ) : (
                                <input className="input mono" style={{ flex: 1, minWidth: 0 }}
                                  type={p.type === "integer" || p.type === "number" ? "number" : "text"}
                                  value={typeof form[p.name] === "boolean" ? "" : (form[p.name] as string | undefined) ?? ""}
                                  placeholder={p.default !== undefined ? `默认 ${JSON.stringify(p.default)}` : p.description || p.type}
                                  onChange={e => setForm(f => ({ ...f, [p.name]: e.target.value === "" ? undefined : e.target.value }))} />
                              )}
                              <span className="pf-type">
                                {p.type}{p.default !== undefined ? ` = ${JSON.stringify(p.default)}` : ""} · {p.required ? "必填" : "可选"}
                              </span>
                            </div>
                          ))}
                        </div>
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
            )}

            <div className="card">
              <div className="card-head">
                <div>
                  <div className="card-title">执行历史</div>
                  <div className="card-hint">该会话的 action_runs 记录</div>
                </div>
              </div>
              <div style={{ padding: "0 20px 16px" }}>
                {runs.data ? (
                  runs.data.items.length > 0
                    ? <RunsTable runs={runs.data.items} compact />
                    : <Empty>还没有执行过 action</Empty>
                ) : <Loading />}
              </div>
            </div>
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
