// 运行能力弹层：选 mode 兼容的 profile + 按 run_schema 填初始化参数（url / init params）→ POST /api/actors/{a}/run
// auto 模式（资源详情页"重新获取"用）：run 成功后自动 invoke 指定 action 并 close，一键完成
import { useMemo, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ActorInfo, ProfileInfo, RunSchema } from "../api/types";
import { useToast } from "./Toast";
import { ModeBadge } from "./ui";
import { ParamForm, paramDefaults, buildParams, missingRequired, FormState } from "./ParamForm";

type AutoStep = "form" | "running" | "done" | "failed";

export function RunModal({ actor, profiles, initial, auto, onClose, onRun, onDone }: {
  actor: ActorInfo;
  profiles: ProfileInfo[];
  /** 预填：url（顶层）/ params 键值（重抓时来自 refetch 解析结果） */
  initial?: { url?: string | null; params?: Record<string, unknown> };
  /** 传入则运行成功后自动执行该 action 并关闭会话（结果就地展示） */
  auto?: { action: string };
  onClose: () => void;
  /** 非 auto 模式：run 成功后回调（跳转会话页）；auto 模式不回调 */
  onRun?: (sid: string) => void;
  /** auto 模式：action 执行成功后回调（刷新详情数据） */
  onDone?: () => void;
}) {
  const { showToast } = useToast();
  const compat = useMemo(() => profiles.filter(p => p.mode === actor.mode), [profiles, actor]);
  const [profile, setProfile] = useState<string | null>(
    compat.length === 1 ? compat[0].name : null,
  );
  const [url, setUrl] = useState(initial?.url ?? actor.run?.url?.default ?? "");
  const [form, setForm] = useState<FormState>(() => ({
    ...paramDefaults(actor.run?.params ?? []),
    ...(initial?.params as FormState ?? {}),
  }));
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState<AutoStep>("form");
  const [failMsg, setFailMsg] = useState("");
  const [stats, setStats] = useState<Record<string, unknown> | null>(null);

  // 兼容旧后端（无 run 字段）：browser 默认要求 url
  const rs: RunSchema = actor.run ?? { url: { required: actor.mode === "browser" }, params: [] };
  const urlRequired = rs.url != null && rs.url.required !== false;
  const missing = missingRequired(rs.params, form);
  // requires_any：组内 url/params 至少提供一个（如 search 系 query/url 二选一）
  const anyMissing = (rs.requires_any?.length ?? 0) > 0 && !rs.requires_any!.some(n =>
    n === "url" ? url.trim() !== "" : form[n] !== undefined && form[n] !== "");
  const canRun = profile !== null && (!urlRequired || url.trim() !== "") && missing.length === 0 && !anyMissing;
  const chaining = step === "running" || step === "done" || step === "failed";

  const submit = async () => {
    if (!profile) return;
    setBusy(true);
    let sid = "";
    try {
      const sess = await api.run(actor.name, {
        profile,
        url: url.trim() || undefined,
        params: buildParams(rs.params, form),
      });
      sid = sess.session_id;
      if (auto) {
        // 一键流：run → invoke(action) → close（close 放 finally，失败也释放 profile 名额）
        setStep("running");
        try {
          const res = await api.invoke(sid, auto.action, {});
          const status = (res as { status?: string })?.status;
          const ss = (res as { storage_stats?: Record<string, unknown> })?.storage_stats;
          if (ss && typeof ss === "object") setStats(ss);
          if (status === "error") {
            setFailMsg(String((res as { message?: string })?.message ?? "抓取失败（上游返回 error）"));
            setStep("failed");
          } else {
            setStep("done");
            onDone?.();
          }
        } catch (e) {
          setFailMsg(e instanceof ApiError ? e.message : String(e));
          setStep("failed");
        } finally {
          try { await api.closeSession(sid); } catch { /* 已关闭不阻塞 */ }
        }
      } else {
        showToast(`已运行 ${actor.name} · 会话 ${sid}（init 完成）`);
        onRun?.(sid);
      }
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
    if (!auto) setBusy(false);
  };

  const closeBtn = (
    <button className="btn ghost" onClick={onClose} disabled={step === "running"}>
      {chaining ? "后台收尾中" : "取消"}
    </button>
  );

  return (
    <div className="modal-scrim" onClick={() => { if (step !== "running") onClose(); }}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="card-title">{auto ? `重新获取 · ${actor.name}` : `运行 ${actor.name}`}</div>
            <div className="card-hint">{auto
              ? `选连接后一键执行：run → ${auto.action} → close（数据即存即落库）`
              : "运行 = 创建会话（选连接 + 按 schema 填初始化参数）；action 参数在会话详情页执行时填写"}</div>
          </div>
          {step !== "done" && closeBtn}
        </div>
        <div className="modal-body">
          {step === "form" && (<>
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
          </>)}
          {step === "running" && (
            <div className="card-hint" style={{ padding: "24px 0", textAlign: "center" }}>
              已创建会话 · 正在执行 {auto?.action} …（抓取可能需要几十秒，完成后会话自动关闭）
            </div>
          )}
          {step === "done" && (
            <div style={{ padding: "16px 0" }}>
              <div style={{ color: "var(--green)", fontWeight: 600 }}>✓ 重新获取完成，数据已更新</div>
              {stats && (
                <div className="card-hint mono" style={{ marginTop: 8 }}>
                  落库：新增 {String(stats.added ?? 0)} · 更新 {String(stats.updated ?? 0)} · 跳过 {String(stats.skipped ?? 0)}
                </div>
              )}
            </div>
          )}
          {step === "failed" && (
            <div style={{ padding: "16px 0" }}>
              <div style={{ color: "var(--red)", fontWeight: 600 }}>✗ 重新获取失败</div>
              <div className="card-hint" style={{ marginTop: 8 }}>{failMsg}</div>
              <div className="card-hint" style={{ marginTop: 4 }}>会话已关闭，可调整后重试</div>
            </div>
          )}
        </div>
        <div className="modal-foot">
          <span className="card-hint">会话不持久化，服务器重启即失效（数据无损）</span>
          {step === "form" && (
            <button className="btn primary" disabled={!canRun || busy} onClick={submit}>
              {auto ? "开始重新获取" : "运行（获得 session_id）"}
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
