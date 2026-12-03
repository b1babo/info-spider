// 能力清单：左列 actor 列表（过滤 + 平台分组折叠 + 独立滚动），右列详情（actions + 参数）+ 运行 → RunModal
// 选中态同步到 URL（/actors/{name}），刷新/直链可定位；布局与设计稿定稿一致（双栏独立滚动 + 分组折叠）
import { useNavigate, useParams, Navigate } from "react-router-dom";
import { useEffect, useRef, useState } from "react";
import { api } from "../api/client";
import type { ActorInfo } from "../api/types";
import { useApi, usePoll } from "../hooks/useApi";
import { Empty, Loading, ErrorState, ModeBadge, ParamChips } from "../components/ui";
import { RunModal } from "../components/RunModal";
import { IconArrowRight, IconBlocks, IconPlay } from "../components/icons";

// 平台分组：actor 名前缀 → 分组（未知前缀落「其他」）
const PLATFORMS = [
  { key: "twitter", label: "Twitter/X" },
  { key: "reddit", label: "Reddit" },
  { key: "google", label: "Google" },
  { key: "bing", label: "Bing" },
  { key: "product_hunt", label: "Product Hunt" },
  { key: "other", label: "其他" },
];
const platOf = (n: string) => PLATFORMS.find(p => n.startsWith(p.key))?.key ?? "other";

export function Actors() {
  const nav = useNavigate();
  const { name } = useParams();
  const list = useApi(() => api.actors(), []);
  const profiles = usePoll(() => api.profiles(), [], 5000); // 占用状态要新鲜，供 RunModal 禁用判定
  const [running, setRunning] = useState<string | null>(null);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const listRef = useRef<HTMLDivElement | null>(null);

  const kw = q.trim().toLowerCase();
  const currentName = name ?? list.data?.actors[0]?.name;

  // 选中项所在分组自动展开（点选 / 深链首载）
  useEffect(() => {
    if (currentName) setOpen(o => ({ ...o, [platOf(currentName)]: true }));
  }, [currentName]);

  // 选中项始终滚进可视区
  useEffect(() => {
    const el = listRef.current?.querySelector(".actor-item.active");
    if (el) el.scrollIntoView({ block: "nearest" });
  }, [currentName, kw, list.data]);

  if (list.error) return <div className="view-wrap fade-in" data-screen-label="能力"><div className="card"><ErrorState error={list.error} onRetry={list.reload} /></div></div>;
  if (!list.data) return <div className="view-wrap fade-in" data-screen-label="能力"><Loading /></div>;

  const actors = list.data.actors;
  // URL 里带了不存在的能力名 → 回列表页
  if (name && !actors.some(a => a.name === name)) return <Navigate to="/actors" replace />;

  const current = actors.find(a => a.name === (name ?? actors[0]?.name)) ?? null;
  const filtered = kw ? actors.filter(a => `${a.name} ${a.description}`.toLowerCase().includes(kw)) : actors;
  const actionCount = filtered.reduce((s, a) => s + a.actions.length, 0);

  const toggle = (p: string) => setOpen(o => ({ ...o, [p]: !o[p] }));
  const pickActor = (aName: string) => {
    nav(`/actors/${aName}`);
    setOpen(o => ({ ...o, [platOf(aName)]: true }));
  };

  const renderItem = (a: ActorInfo) => (
    <button key={a.name}
      className={"actor-item" + (current?.name === a.name ? " active" : "")}
      onClick={() => pickActor(a.name)}>
      <span className="a-name">{a.name}</span>
      <span className="a-desc">{a.description}</span>
      <span style={{ marginTop: 3 }}><ModeBadge mode={a.mode} /></span>
    </button>
  );

  return (
    <div className="view-wrap fade-in" data-screen-label="能力">
      <div className="topbar">
        <div>
          <div className="topbar-title">能力</div>
          <div className="topbar-sub">{actors.length} 个内置能力 · src/actors/ 自动发现 · 每个能力注册一组 action</div>
        </div>
      </div>

      <div className="actors-grid">
        <div className="card" style={{ padding: 0 }}>
          <input className="actor-filter" placeholder="过滤：名称 / 描述…" value={q}
            onChange={e => setQ(e.target.value)} />
          <div className="actor-scroll" ref={listRef}>
            {kw ? (
              // 过滤模式：平铺匹配项，不受折叠影响
              <div className="actor-list" style={{ padding: 0 }}>
                {filtered.map(renderItem)}
              </div>
            ) : (
              <div className="actor-list" style={{ padding: 0, gap: 0 }}>
                {PLATFORMS.map(p => {
                  const items = actors.filter(a => platOf(a.name) === p.key);
                  if (!items.length) return null;
                  const op = !!open[p.key];
                  return (
                    <div key={p.key}>
                      <button className={"actor-group-head" + (op ? " open" : "")} onClick={() => toggle(p.key)}>
                        <span className="chev"><IconArrowRight size={11} /></span>
                        <span>{p.label}</span>
                        <span className="cnt">{items.length}</span>
                      </button>
                      {op && <div style={{ display: "flex", flexDirection: "column", gap: 2 }}>{items.map(renderItem)}</div>}
                    </div>
                  );
                })}
              </div>
            )}
            {filtered.length === 0 && (
              <div className="card-hint" style={{ padding: "10px 12px" }}>没有匹配的 Actor · 清空过滤词重试</div>
            )}
          </div>
          <div className="actor-foot">{filtered.length}/{actors.length} 个能力 · 共 {actionCount} 个 action</div>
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

            <div className="detail-scroll" style={{ padding: "4px 20px 16px" }}>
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
                      {act.result && Object.keys(act.result).length > 0 && (
                        <div className="card-hint" style={{ marginTop: 4 }}>
                          <span style={{ color: "var(--text-2)", fontWeight: 550 }}>返回 </span>
                          {Object.entries(act.result).map(([k, f]) =>
                            `${k}: ${f.type}${f.description ? `（${f.description}）` : ""}`
                          ).join(" · ")}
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
