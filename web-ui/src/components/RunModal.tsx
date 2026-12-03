// 运行能力弹层：选 mode 兼容的 profile + 按 run_schema 填初始化参数（url / init params）→ POST /api/actors/{a}/run
import { useMemo, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ActorInfo, ProfileInfo, RunSchema } from "../api/types";
import { useToast } from "./Toast";
import { ModeBadge } from "./ui";
import { ParamForm, paramDefaults, buildParams, missingRequired, FormState } from "./ParamForm";

export function RunModal({ actor, profiles, onClose, onRun }: {
  actor: ActorInfo;
  profiles: ProfileInfo[];
  onClose: () => void;
  onRun: (sid: string) => void;
}) {
  const { showToast } = useToast();
  const compat = useMemo(() => profiles.filter(p => p.mode === actor.mode), [profiles, actor]);
  const [profile, setProfile] = useState<string | null>(
    compat.length === 1 ? compat[0].name : null,
  );
  const [url, setUrl] = useState(actor.run?.url?.default ?? "");
  const [form, setForm] = useState<FormState>(() => paramDefaults(actor.run?.params ?? []));
  const [busy, setBusy] = useState(false);

  // 兼容旧后端（无 run 字段）：browser 默认要求 url
  const rs: RunSchema = actor.run ?? { url: { required: actor.mode === "browser" }, params: [] };
  const urlRequired = rs.url != null && rs.url.required !== false;
  const missing = missingRequired(rs.params, form);
  // requires_any：组内 url/params 至少提供一个（如 search 系 query/url 二选一）
  const anyMissing = (rs.requires_any?.length ?? 0) > 0 && !rs.requires_any!.some(n =>
    n === "url" ? url.trim() !== "" : form[n] !== undefined && form[n] !== "");
  const canRun = profile !== null && (!urlRequired || url.trim() !== "") && missing.length === 0 && !anyMissing;

  const submit = async () => {
    if (!profile) return;
    setBusy(true);
    try {
      const sess = await api.run(actor.name, {
        profile,
        url: url.trim() || undefined,
        params: buildParams(rs.params, form),
      });
      showToast(`已运行 ${actor.name} · 会话 ${sess.session_id}（init 完成）`);
      onRun(sess.session_id);
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="modal-scrim" onClick={onClose}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="card-title">运行 {actor.name}</div>
            <div className="card-hint">运行 = 创建会话（选连接 + 按 schema 填初始化参数）；action 参数在会话详情页执行时填写</div>
          </div>
          <button className="btn ghost" onClick={onClose}>取消</button>
        </div>
        <div className="modal-body">
          <div>
            <div className="pick-label" style={{ marginBottom: 8 }}>连接 profile</div>
            <div className="pick-list">
              {compat.map(p => {
                const free = (p.max_sessions ?? 3) - (p.busy_count ?? 0);
                return (
                <button key={p.name} className={"pick-item" + (profile === p.name ? " on" : "")} disabled={free <= 0}
                  onClick={() => setProfile(p.name)}>
                  <span className="pick-name">{p.name}</span>
                  <span className="pick-desc">{p.target}</span>
                  <span style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                    <ModeBadge mode={p.mode} />
                    {free <= 0 ? <span className="badge run">满载</span>
                      : <span className="badge ghost">空闲 {free}/{p.max_sessions ?? 3}</span>}
                  </span>
                </button>
                );
              })}
              {compat.length === 0 && (
                <div className="pick-desc">没有 mode 兼容的 profile · 先在 config.yaml 添加</div>
              )}
            </div>
          </div>
          <div>
            <div className="pick-label" style={{ marginBottom: 8 }}>目标 URL{rs.url == null || !urlRequired ? "（可选）" : ""}</div>
            {rs.url != null ? (
              <>
                <input className="input mono" placeholder={rs.url.example ?? rs.url.default ?? "https://…"}
                  value={url} onChange={e => setUrl(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter" && canRun && !busy) submit(); }} />
                <div className="card-hint" style={{ marginTop: 6 }}>
                  {urlRequired && url.trim() === "" && <span style={{ color: "var(--red)" }}>必填 · </span>}
                  {rs.url.description ?? "init 会导航到该页面"}
                </div>
              </>
            ) : (
              <div className="card-hint">该 actor 不需要 URL（init 自动导航固定页面 / 纯 API 模式）</div>
            )}
          </div>
          {(rs.params.length > 0 || missing.length > 0 || anyMissing) && (
            <div>
              <div className="pick-label" style={{ marginBottom: 8 }}>初始化参数</div>
              <ParamForm specs={rs.params} form={form} onChange={setForm} />
              {missing.length > 0 && (
                <div className="card-hint" style={{ color: "var(--red)", marginTop: 6 }}>
                  必填参数未填：{missing.map(p => p.name).join(", ")}
                </div>
              )}
              {anyMissing && (
                <div className="card-hint" style={{ color: "var(--red)", marginTop: 6 }}>
                  {rs.requires_any!.join(" 与 ")} 至少提供一个
                </div>
              )}
            </div>
          )}
        </div>
        <div className="modal-foot">
          <span className="card-hint">会话不持久化，服务器重启即失效（数据无损）</span>
          <button className="btn primary" disabled={!canRun || busy} onClick={submit}>
            运行（获得 session_id）
          </button>
        </div>
      </div>
    </div>
  );
}
