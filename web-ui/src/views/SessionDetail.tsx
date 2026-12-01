// 会话详情：轮询会话状态 + 执行 action（选 action / JSON 参数 / 结果）+ 执行历史 + 关闭
import { useMemo, useState } from "react";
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
  const [paramsText, setParamsText] = useState("{}");
  const [invoking, setInvoking] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  const runs = useApi(
    () => (sid ? api.actionsLog({ session_id: sid, limit: 50 }) : Promise.resolve(null)),
    [sid, sess.data?.actions_done.length],
  );

  const action = actorInfo?.actions.find(a => a.name === actionName) ?? null;
  const defaultParams = useMemo(() => {
    const o: Record<string, unknown> = {};
    for (const p of action?.params?.params ?? []) {
      if (p.default !== undefined) o[p.name] = p.default;
    }
    return o;
  }, [action]);

  const pickAction = (name: string) => {
    setActionName(name);
    const a = actorInfo?.actions.find(x => x.name === name);
    const o: Record<string, unknown> = {};
    for (const p of a?.params?.params ?? []) if (p.default !== undefined) o[p.name] = p.default;
    setParamsText(JSON.stringify(o, null, 2));
    setResult(null);
  };

  const invoke = async () => {
    if (!sid || !actionName) return;
    let params: Record<string, unknown>;
    try {
      params = paramsText.trim() ? JSON.parse(paramsText) : {};
    } catch (e) {
      showToast(`参数不是合法 JSON：${(e as Error).message}`);
      return;
    }
    setInvoking(true);
    try {
      const res = await api.invoke(sid, actionName, params);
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
    const body = JSON.stringify({ params: (() => { try { return JSON.parse(paramsText); } catch { return {}; } })() });
    return `curl -X POST http://127.0.0.1:7666/api/sessions/${sid}/actions/${actionName || "{action}"} \\\n  -H "Content-Type: application/json" \\\n  -d '${body}'`;
  };

  if (gone) {
    return (
      <div className="view-wrap fade-in" data-screen-label="会话详情">
        <div className="card"><Empty>会话不存在或服务器已重启（会话不持久化）· <Link to="/sessions" style={{ color: "var(--accent)" }}>返回会话列表</Link></Empty></div>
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
                        <button className="btn primary" disabled={!actionName || invoking} onClick={invoke}>
                          <IconPlay size={13} />{invoking ? "执行中…" : "执行"}
                        </button>
                      </div>
                      {action && (
                        <div className="card-hint" style={{ marginTop: 8 }}>
                          {action.params?.params?.length
                            ? action.params.params.map(pp =>
                                `${pp.name}: ${pp.type}${pp.default !== undefined ? ` = ${JSON.stringify(pp.default)}` : ""}${pp.required ? "（必填）" : ""}`
                              ).join(" · ")
                            : "该 action 无参数"}
                        </div>
                      )}
                      <textarea className="input mono" rows={5}
                        style={{ marginTop: 10, height: "auto", padding: 10, fontSize: 12, lineHeight: 1.6, resize: "vertical" }}
                        value={paramsText} onChange={e => setParamsText(e.target.value)}
                        placeholder="{}" />
                      <div style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
                        <button className="btn ghost" onClick={() => setParamsText(JSON.stringify(defaultParams, null, 2))}>
                          <IconRefresh size={12} /> 恢复默认参数
                        </button>
                        {actionName && (
                          <button className="btn ghost" onClick={() => copyText(buildCurl(), showToast, "已复制 curl")}>
                            复制 curl
                          </button>
                        )}
                      </div>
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
                <div className="meta-row"><span className="meta-k">创建于</span><span className="meta-v">{s.created_at ? `${fmtDate(s.created_at * 1000)} ${fmtTime(s.created_at * 1000)}` : "—"}</span></div>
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
