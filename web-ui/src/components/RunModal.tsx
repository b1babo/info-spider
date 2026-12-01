// 运行能力弹层：选 mode 兼容的 profile（+ 浏览器模式的目标 URL）→ POST /api/actors/{a}/run
import { useMemo, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ActorInfo, ProfileInfo } from "../api/types";
import { useToast } from "./Toast";
import { ModeBadge } from "./ui";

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
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState(false);

  const canRun = profile !== null && (!actor.mode.startsWith("browser") || url.trim() !== "");

  const submit = async () => {
    if (!profile) return;
    setBusy(true);
    try {
      const sess = await api.run(actor.name, {
        profile,
        url: url.trim() || undefined,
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
            <div className="card-hint">选连接（+ 目标 URL）→ POST /api/actors/{"{actor}"}/run 实例化为会话，拿 session_id 调 action</div>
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
          {actor.mode === "browser" && (
            <div>
              <div className="pick-label" style={{ marginBottom: 8 }}>目标 URL</div>
              <input className="input mono" placeholder="https://x.com/elonmusk"
                value={url} onChange={e => setUrl(e.target.value)}
                onKeyDown={e => { if (e.key === "Enter" && canRun && !busy) submit(); }} />
              {url.trim() === "" && <div className="card-hint" style={{ marginTop: 6 }}>浏览器模式需要 URL（init 会导航到该页面）</div>}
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
