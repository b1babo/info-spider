// 连接（profiles）：卡片展示健康状态/占用 + 探测 + 编辑 + 兼容能力
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApi, usePoll } from "../hooks/useApi";
import { Badge, ModeBadge, Loading, ErrorState, Empty, copyText, browserCommand } from "../components/ui";
import { useToast } from "../components/Toast";
import { relTime, fmtUptime } from "../lib/format";
import { IconPlug, IconRefresh, IconCopy, IconEdit } from "../components/icons";
import { ProfileModal } from "../components/ProfileModal";
import type { ProfileDetail } from "../api/types";

function healthBadge(h: string) {
  if (h === "online") return <Badge tone="on">在线</Badge>;
  if (h === "offline") return <Badge tone="off">离线</Badge>;
  return <Badge tone="ghost">未检测</Badge>;
}

export function Profiles() {
  const { showToast } = useToast();
  const nav = useNavigate();
  const page = usePoll(() => api.profiles(), [], 4000); // 轮询：占用/健康状态实时反映服务器端变化
  const actors = useApi(() => api.actors(), []);
  const sessions = usePoll(() => api.sessions(), [], 4000); // 占用会话的运行信息（actor/时长）
  const [checking, setChecking] = useState<string | null>(null);
  // 弹层：null 关闭 / {kind:"create"} 新增 / {kind:"edit"} 编辑（先取详情再弹）
  const [modal, setModal] = useState<{ kind: "create" } | { kind: "edit"; profile: ProfileDetail } | null>(null);
  const [editLoading, setEditLoading] = useState<string | null>(null);

  if (page.error) return <div className="view-wrap fade-in" data-screen-label="连接"><div className="card"><ErrorState error={page.error} onRetry={page.reload} /></div></div>;
  if (!page.data) return <div className="view-wrap fade-in" data-screen-label="连接"><Loading /></div>;

  const profiles = page.data.profiles;
  const online = profiles.filter(p => p.health === "online").length;
  const busy = profiles.filter(p => p.busy).length;
  const sessMap = new Map((sessions.data?.sessions ?? []).map(s => [s.session_id, s]));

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

  // 编辑：拉取详情（含原始 proxy/params，预填表单）后弹层
  const openEdit = async (name: string) => {
    setEditLoading(name);
    try {
      const detail = await api.profile(name);
      setModal({ kind: "edit", profile: detail });
    } catch (e) {
      showToast(String(e));
    }
    setEditLoading(null);
  };

  return (
    <div className="view-wrap fade-in" data-screen-label="连接">
      <div className="topbar">
        <div>
          <div className="topbar-title">连接</div>
          <div className="topbar-sub">{profiles.length} 个 profile（config.yaml）· {online} 在线 · 并发上限默认 3/profile（max_sessions 可调）· {busy} 已满载</div>
        </div>
        <div className="topbar-actions">
          <button className="btn primary" onClick={() => setModal({ kind: "create" })}>新增 profile</button>
        </div>
      </div>

      <div className="profile-grid">
        {profiles.map(p => {
          const compat = (actors.data?.actors ?? []).filter(a => a.mode === p.mode);
          const cmd = p.mode === "browser" && p.browser_host
            ? browserCommand(p.browser_type ?? "msedge", p.port ?? "", p.name)
            : null;
          return (
            <div className="card profile-card" key={p.name}>
              {/* 单行头部：名字 | mode/健康/探测/编辑 —— 两端同一水平线 */}
              <div className="card-head profile-head">
                <div style={{ display: "flex", alignItems: "center", gap: 6, minWidth: 0 }}>
                  <span className="card-title mono">{p.name}</span>
                  <button className="icon-btn sm" title="复制名称"
                    onClick={() => copyText(p.name, showToast, "已复制 profile 名")}>
                    <IconCopy size={12} />
                  </button>
                </div>
                <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                  <ModeBadge mode={p.mode} />
                  {healthBadge(p.health)}
                  {p.checked_at && p.health !== "unchecked" && (
                    <span className="card-hint" title={`检测时间 ${p.checked_at}`}>
                      {relTime(p.checked_at)}检测
                    </span>
                  )}
                  <button className="btn sm" title="编辑连接配置（写回 config.yaml 热加载）"
                    disabled={editLoading === p.name} onClick={() => openEdit(p.name)}>
                    <IconEdit size={11} />{editLoading === p.name ? "载入中…" : "编辑"}
                  </button>
                  <button className="btn sm" title="健康探测" disabled={checking === p.name} onClick={() => check(p.name)}>
                    <IconRefresh size={11} />{checking === p.name ? "探测中…" : "探测"}
                  </button>
                </div>
              </div>
              <div className="card-hint mono profile-target">{p.target}</div>

              {/* 启动命令：browser 模式展示远程浏览器启动方式，可复制 */}
              {cmd && (
                <div className="health-line">
                  <span className="card-hint">启动命令</span>
                  <span className="cmd-row">
                    <code className="mono" title={`在 ${p.browser_host} 上执行的启动命令`}>{cmd}</code>
                    <button className="icon-btn sm" title="复制启动命令"
                      onClick={() => copyText(cmd, showToast, "已复制启动命令")}>
                      <IconCopy size={12} />
                    </button>
                  </span>
                </div>
              )}

              <div className="health-line">
                <span className="card-hint">兼容能力</span>
                <span style={{ display: "flex", gap: 5, flexWrap: "wrap", justifyContent: "flex-end" }}>
                  {compat.length > 0
                    ? compat.map(a => <span className="tag mono" key={a.name} style={{ color: "var(--text-2)", background: "var(--surface-2)" }}>{a.name}</span>)
                    : <span className="card-hint">无（模式不匹配的 actor 不可用此连接）</span>}
                </span>
              </div>

              {/* 占用槽位：正在使用该 profile 的会话（最多展示 3 个，点击进详情） */}
              <div className="health-line">
                <span className="card-hint">占用 {p.busy_count ?? 0}/{p.max_sessions ?? 3}</span>
                <span style={{ display: "flex", flexDirection: "column", gap: 5, alignItems: "flex-end" }}>
                  {(p.busy_sessions ?? []).length > 0
                    ? p.busy_sessions!.slice(0, 3).map(sid => {
                        const s = sessMap.get(sid);
                        return (
                          <button className="occ-session" key={sid} title="查看会话详情"
                            onClick={() => nav(`/sessions/${sid}`)}>
                            <span className="mono">{sid}</span>
                            {s && <span className="card-hint">{s.actor} · {fmtUptime(s.uptime_seconds)}</span>}
                          </button>
                        );
                      })
                    : <span className="card-hint">空闲</span>}
                </span>
              </div>
            </div>
          );
        })}
      </div>

      {profiles.length === 0 && (
        <div className="card"><Empty icon={<IconPlug size={26} />}>config.yaml 中没有 profile · 点右上角「新增 profile」创建</Empty></div>
      )}

      {modal && (
        <ProfileModal profiles={profiles}
          editing={modal.kind === "edit" ? modal.profile : null}
          onClose={() => setModal(null)}
          onSaved={() => { setModal(null); page.reload(); }} />
      )}
    </div>
  );
}
