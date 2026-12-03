// 连接（profiles）：卡片展示健康状态/占用 + 探测 + 兼容能力
import { useState } from "react";
import { api } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { Badge, ModeBadge, Loading, ErrorState, Empty, copyText } from "../components/ui";
import { useToast } from "../components/Toast";
import { relTime } from "../lib/format";
import { IconPlug, IconRefresh, IconCopy } from "../components/icons";

function healthBadge(h: string) {
  if (h === "online") return <Badge tone="on">在线</Badge>;
  if (h === "offline") return <Badge tone="off">离线</Badge>;
  return <Badge tone="ghost">未检测</Badge>;
}

export function Profiles() {
  const { showToast } = useToast();
  const page = usePoll(() => api.profiles(), [], 4000); // 轮询：占用/健康状态实时反映服务器端变化
  const actors = useApi(() => api.actors(), []);
  const [checking, setChecking] = useState<string | null>(null);

  if (page.error) return <div className="view-wrap fade-in" data-screen-label="连接"><div className="card"><ErrorState error={page.error} onRetry={page.reload} /></div></div>;
  if (!page.data) return <div className="view-wrap fade-in" data-screen-label="连接"><Loading /></div>;

  const profiles = page.data.profiles;
  const online = profiles.filter(p => p.health === "online").length;
  const busy = profiles.filter(p => p.busy).length;

  const check = async (name: string) => {
    setChecking(name);
    try {
      const res = await api.checkProfile(name) as { health?: string };
      showToast(`${name} 探测完成 · ${res.health ?? "?"}`);
      await page.reload();
    } catch (e) {
      showToast(String(e));
    }
    setChecking(null);
  };

  return (
    <div className="view-wrap fade-in" data-screen-label="连接">
      <div className="topbar">
        <div>
          <div className="topbar-title">连接</div>
          <div className="topbar-sub">{profiles.length} 个 profile（config.yaml）· {online} 在线 · 并发上限默认 3/profile（max_sessions 可调）· {busy} 已满载</div>
        </div>
      </div>

      <div className="profile-grid">
        {profiles.map(p => {
          const compat = (actors.data?.actors ?? []).filter(a => a.mode === p.mode);
          return (
            <div className="card profile-card" key={p.name}>
              <div className="card-head">
                <div>
                  <div className="card-title mono" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {p.name}
                    <button className="icon-btn sm" title="复制名称"
                      onClick={() => copyText(p.name, showToast, "已复制 profile 名")}>
                      <IconCopy size={12} />
                    </button>
                    {p.busy ? (
                      <Badge tone="run" pulse title={(p.busy_sessions ?? []).join(", ")}>
                        占用中 · {p.busy_count ?? 0}/{p.max_sessions ?? 3}
                      </Badge>
                    ) : (p.busy_count ?? 0) > 0 && (
                      <Badge tone="ghost" title={(p.busy_sessions ?? []).join(", ")}>
                        占用 {p.busy_count}/{p.max_sessions ?? 3}
                      </Badge>
                    )}
                  </div>
                  <div className="card-hint mono">{p.target}</div>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <ModeBadge mode={p.mode} />
                  {healthBadge(p.health)}
                  {p.checked_at && p.health !== "unchecked" && (
                    <span className="card-hint" title={`检测时间 ${p.checked_at}`}>
                      {relTime(p.checked_at)}检测
                    </span>
                  )}
                  <button className="btn sm" title="健康探测" disabled={checking === p.name} onClick={() => check(p.name)}>
                    <IconRefresh size={11} />{checking === p.name ? "探测中…" : "探测"}
                  </button>
                </div>
              </div>
              <div style={{ padding: "0 20px 16px" }}>
                <div className="health-line">
                  <span className="card-hint">兼容能力</span>
                  <span style={{ display: "flex", gap: 5, flexWrap: "wrap" }}>
                    {compat.length > 0
                      ? compat.map(a => <span className="tag mono" key={a.name} style={{ color: "var(--text-2)", background: "var(--surface-2)" }}>{a.name}</span>)
                      : <span className="card-hint">无（模式不匹配的 actor 不可用此连接）</span>}
                  </span>
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {profiles.length === 0 && (
        <div className="card"><Empty icon={<IconPlug size={26} />}>config.yaml 中没有 profile · 添加后重启服务器</Empty></div>
      )}
    </div>
  );
}
