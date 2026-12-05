// 资源详情：谱系（父 → 本资源 → 产出 → 评论）+ 相关链接 + 指标 + 增长历史 + 原始 JSON + 删除 + 重新获取
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta } from "../lib/platforms";
import { typeMeta, metricsFor } from "../lib/resourceTypes";
import { fmtNum, fmtDate, fmtTime } from "../lib/format";
import { Loading, ErrorState, Empty, CopyButton, ConfirmDialog } from "../components/ui";
import { HistoryChart } from "../components/charts";
import { RunModal } from "../components/RunModal";
import { useToast } from "../components/Toast";
import { IconBack, IconExternal, IconHeart, IconReply, IconTrash } from "../components/icons";
import type { ActorInfo, ProfileInfo, RefetchInfo, ResourceSummary, ResourceLink } from "../api/types";

/** 谱系区块里的可跳转资源行 */
function LineageRow({ r }: { r: ResourceSummary }) {
  const p = platformMeta(r.platform);
  const t = typeMeta(r.resource_type);
  const text = (r.content || r.description || `#${r.pk}`).slice(0, 90);
  return (
    <Link to={`/resources/${r.pk}`} className="lineage-row">
      <span className="dot" style={{ background: p.color }}></span>
      <span className="badge ghost">{t.label}</span>
      <span className="lr-content">{text}</span>
      {r.author?.name && <span className="sub">@{r.author.name}</span>}
    </Link>
  );
}

/** 相关链接（raw.resource_links）：两类语义（CONTENT_LINK_TYPES/REF_LINK_TYPES）按 type 分桶——
 *  内容组成：link/video = 列表行（直达），image = 缩略图网格（点开原图）；资源指涉 = 列表行（带来源作者） */
/** 资源指涉类（镜像 src/models.py REF_LINK_TYPES）：引用/转推/话题串/回复对象——对象本身是推文资源 */
const REF_LINK_TYPES = new Set(["quoted_tweet", "retweeted_tweet", "conversation_thread", "reply_to"]);

const RL_LABEL: Record<string, string> = {
  link: "外部链接", image: "图片", video: "视频",
  quoted_tweet: "引用推文", retweeted_tweet: "转推来源", conversation_thread: "话题串",
  reply_to: "回复对象",
};

/** 父块标题：按关系来源（via）× 子类型措辞——对话关系不说"产出" */
function parentBlockTitle(parents: ResourceSummary[], childType: string): string {
  const hasComment = parents.some(p => p.via === "comment");
  const hasOutput = parents.some(p => p.via === "output");
  if (hasComment && hasOutput) return "← 父资源";
  if (hasComment) return childType === "tweet" ? "← 被回复的推文（父）" : "← 所属帖子（父）";
  return childType === "comment" ? "← 所回复的评论（父）" : "← 由以下资源产出（父）";
}

function ResourceLinks({ links }: { links: ResourceLink[] }) {
  const images = links.filter(l => l.type === "image" && l.url);
  const rows = links.filter(l => l.type !== "image" && l.url);
  const host = (u: string) => { try { return new URL(u).host; } catch { return u; } };
  return (
    <div className="rl-wrap">
      {rows.length > 0 && (
        <div className="rl-list">
          {rows.map((l, i) => {
            // 资源指涉（REF_LINK_TYPES）显示来源作者（推文链图标），内容组成显示域名（外链图标）
            const traced = REF_LINK_TYPES.has(l.type);
            const label = l.author ? `@${l.author}` : host(l.url);
            return (
              <a className="rl-row" key={i} href={l.url} target="_blank" rel="noreferrer" title={l.url}>
                <span className="rl-ico">{traced ? <IconReply size={12} /> : <IconExternal size={12} />}</span>
                <span className="badge ghost">{RL_LABEL[l.type] ?? l.type}</span>
                <span className="rl-txt mono">{label}</span>
              </a>
            );
          })}
        </div>
      )}
      {images.length > 0 && (
        <div className="rl-thumbs">
          {images.map((l, i) => (
            <a key={i} href={l.url} target="_blank" rel="noreferrer" title={l.author || "图片"}>
              <img className="rl-thumb" src={l.url} alt={l.author || "图片"}
                   loading="lazy" onError={e => { (e.target as HTMLImageElement).style.display = "none"; }} />
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

/** 标签行：非编辑态 = chips + 小加号；编辑态 = 就地 chips 编辑（回车/逗号添加，点 × 删除） */
function TagRow({ pk, initial, onSaved }: { pk: number; initial: string[]; onSaved: () => void }) {
  const [editing, setEditing] = useState(false);
  const [tags, setTags] = useState<string[]>(initial);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const { showToast } = useToast();

  const addTag = (raw: string) => {
    const t = raw.replace(/[,，]/g, "").trim().replace(/^#+/, "").trim();
    if (t && !tags.includes(t)) setTags(prev => [...prev, t]);
    setInput("");
  };

  const save = async () => {
    setBusy(true);
    try {
      await api.updateResource(pk, { hashtags: tags });
      showToast(tags.length ? `已保存 ${tags.length} 个标签` : "已清空标签");
      setEditing(false);
      onSaved();
    } catch (e) {
      showToast(`保存失败：${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  if (!editing) {
    return (
      <div className="tag-row">
        {tags.map(t => <span className="tag" key={t}>#{t}</span>)}
        <button className="tag tag-add" onClick={() => setEditing(true)}
                title={tags.length ? "编辑标签" : "添加标签"}>
          {tags.length ? "＋" : "＋ 标签"}
        </button>
      </div>
    );
  }

  return (
    <div className="tag-row editing">
      <div className="tag-edit-list">
        {tags.length > 0 ? tags.map((t, i) => (
          <span className="tag edit" key={t}>
            {t}
            <button onClick={() => setTags(prev => prev.filter((_, j) => j !== i))} title="移除">×</button>
          </span>
        )) : <span className="card-hint">暂无标签</span>}
        <input className="tag-input-inline" autoFocus value={input} placeholder="输入标签，回车添加…"
          onChange={e => { const v = e.target.value; if (/[，,]/.test(v)) addTag(v); else setInput(v); }}
          onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addTag(input); } }} />
      </div>
      <div className="tag-edit-foot">
        <span className="card-hint">人工标签受保护：再次抓取抓到空标签时不会覆盖此修改</span>
        <div style={{ display: "flex", gap: 8 }}>
          <button className="btn sm" disabled={busy}
                  onClick={() => { setTags(initial); setInput(""); setEditing(false); }}>取消</button>
          <button className="btn sm primary" onClick={save} disabled={busy}>
            {busy ? "保存中…" : tags.length ? `保存（${tags.length} 个）` : "清空"}
          </button>
        </div>
      </div>
    </div>
  );
}

export function ResourceDetail() {
  const { pk } = useParams();
  const page = useApi(() => api.resource(pk!), [pk]);
  const nav = useNavigate();
  const { showToast } = useToast();
  const [confirmDel, setConfirmDel] = useState(false);
  const [cascade, setCascade] = useState(false);
  const [deleting, setDeleting] = useState(false);
  // 重新获取：进页即解析（404 = 该类型不支持，按钮置灰）；点击时补拉 actor 与 profile 列表
  const [plan, setPlan] = useState<RefetchInfo | null>(null);
  const [planDone, setPlanDone] = useState(false);
  const [refetchActor, setRefetchActor] = useState<ActorInfo | null>(null);
  const [refetchProfiles, setRefetchProfiles] = useState<ProfileInfo[]>([]);
  const [refetchOpen, setRefetchOpen] = useState(false);
  const [refetchBusy, setRefetchBusy] = useState(false);

  useEffect(() => {
    setPlan(null); setPlanDone(false); setRefetchOpen(false);
    api.refetchPlan(pk!).then(setPlan).catch(() => setPlan(null)).finally(() => setPlanDone(true));
  }, [pk]);

  const openRefetch = async () => {
    if (!plan) return;
    setRefetchBusy(true);
    try {
      const [actor, profs] = await Promise.all([api.actor(plan.actor), api.profiles()]);
      setRefetchActor(actor);
      setRefetchProfiles(profs.profiles ?? []);
      setRefetchOpen(true);
    } catch (e) {
      showToast(`无法打开重抓弹层：${(e as Error).message}`);
    }
    setRefetchBusy(false);
  };

  const doDelete = async (resourcePk: number) => {
    setDeleting(true);
    try {
      const res = await api.deleteResource(resourcePk, cascade);
      showToast(`已删除 ${res.count} 条资源`);
      nav("/resources");
    } catch (e) {
      showToast(`删除失败：${(e as Error).message}`);
      setDeleting(false);
    }
  };

  if (page.error) {
    return (
      <div className="view-wrap fade-in" data-screen-label="资源详情">
        <div className="topbar"><div className="topbar-title">资源详情</div></div>
        <div className="card"><ErrorState error={page.error} onRetry={page.reload} /></div>
      </div>
    );
  }
  if (!page.data) return <div className="view-wrap fade-in" data-screen-label="资源详情"><Loading /></div>;

  const r = page.data;
  const p = platformMeta(r.platform);
  const t = typeMeta(r.resource_type);
  const metrics = metricsFor(r.resource_type);
  const author = r.author?.display_name || r.author?.name;
  const conditions = Object.entries(r.conditions ?? {});
  const hasHistory = (r.history?.length ?? 0) > 0;
  const rlinks = ((r.raw as { resource_links?: ResourceLink[] }).resource_links ?? []).filter(l => l.url);

  return (
    <div className="view-wrap fade-in" data-screen-label="资源详情">
      <div className="topbar">
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <Link to="/resources" className="btn ghost" style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
            <IconBack size={14} />返回列表
          </Link>
          <span className="pchip tinted" style={{ ["--pc" as string]: p.color }}>
            <span className="dot" style={{ background: p.color }}></span>{p.label}
          </span>
          <span className="badge ghost">{t.label}</span>
        </div>
        <div className="topbar-actions" style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <span className="mono" style={{ fontSize: 12, color: "var(--text-3)" }}>
            #{r.pk} <CopyButton text={String(r.pk)} doneMsg="已复制 pk" />
          </span>
          <button className="btn sm" onClick={openRefetch} disabled={!plan || refetchBusy}
                  title={planDone && !plan ? "该资源类型不支持重抓（没有匹配的 actor 声明）" : "重跑采集并更新本资源（预填运行弹层，一键完成）"}>
            ↻ 重新获取
          </button>
          <button className="btn sm danger" onClick={() => setConfirmDel(true)} disabled={deleting}>
            <IconTrash size={12} />删除
          </button>
        </div>
      </div>

      <div className="detail-grid">
        <div className="card detail-main">
          <div className="author-line">
            {/* 头像 = 作者名首字母；无作者的资源（搜索结果/关键词）回落平台缩写（同列表行首色块） */}
            <div className="avatar" style={{ background: p.color, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 650 }}>
              {author ? author.slice(0, 1).toUpperCase() : p.mark}
            </div>
            <div>
              <div className="author-name">{author || `${t.label} · ${p.label}`}</div>
              {r.author?.name && <div className="author-handle mono">@{r.author.name}</div>}
            </div>
          </div>
          <div className="detail-content">{r.content || r.description || "（无文本内容）"}</div>
          <TagRow pk={r.pk} initial={r.hashtags ?? []} onSaved={page.reload} />

          {/* —— 谱系区块：父（反查一跳）→ 本资源 → 产出（output_ids）→ 评论（comment_ids）—— */}
          <div className="detail-sec">
            <div className="sec-label">谱系 · 产出的资源 {r.outputs?.length ?? 0} 条</div>
            {(r.parents?.length ?? 0) > 0 && (
              <div className="lineage-block">
                <div className="lineage-title">{parentBlockTitle(r.parents!, r.resource_type)}</div>
                {r.parents.map(pr => <LineageRow key={pr.pk} r={pr} />)}
              </div>
            )}
            {(r.outputs?.length ?? 0) > 0 && (
              <div className="lineage-block">
                <div className="lineage-title">↓ 产出（output_ids）</div>
                {r.outputs.map(or => <LineageRow key={or.pk} r={or} />)}
                {(r.outputs?.length ?? 0) >= 50 && <div className="card-hint">仅显示前 50 条</div>}
              </div>
            )}
            {(r.parents?.length ?? 0) === 0 && (r.outputs?.length ?? 0) === 0 && (r.comments?.length ?? 0) === 0 && (
              <Empty>暂无关联资源（输入只是导航地址时不建档）</Empty>
            )}
          </div>

          {/* —— 相关链接（resource_links）：正文外链 / 图片 / 视频 / 溯源推文 —— */}
          {rlinks.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">相关链接 · {rlinks.length} 条</div>
              <ResourceLinks links={rlinks} />
            </div>
          )}

          {(r.comments?.length ?? 0) > 0 && (
            <div className="detail-sec">
              {/* X 回复与 reddit 评论同挂 comment_ids（对话类子节点）；推文语境叫"回复" */}
              <div className="sec-label">{r.resource_type === "tweet" ? "回复" : "评论"}（comment_ids）· {r.comments.length} 条</div>
              {r.comments.slice(0, 50).map(c => (
                <Link to={`/resources/${c.pk}`} key={c.pk} className="comment lineage-comment">
                  <div className="comment-head">
                    <span className="comment-author">{c.author?.display_name || c.author?.name || "匿名"}</span>
                    {(c.analytics?.likes ?? 0) > 0 && <span className="sub" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><IconHeart size={11} />{fmtNum(c.analytics.likes)}</span>}
                    {c.created && <span className="comment-time">{fmtDate(c.created)}</span>}
                  </div>
                  <div className="comment-body">{c.content}</div>
                </Link>
              ))}
              {r.comments.length >= 50 && <div className="card-hint">仅显示前 50 条</div>}
            </div>
          )}

          {/* —— 数据指标与增长历史均在右栏（rail 数据分析区，条形行式）—— */}

          <div className="detail-sec">
            <div className="sec-label">原始数据（raw JSON）</div>
            <details>
              <summary className="card-hint" style={{ cursor: "pointer" }}>展开查看</summary>
              <pre className="mono" style={{ fontSize: 11.5, lineHeight: 1.6, overflow: "auto", maxHeight: 360, background: "var(--surface-2)", padding: 12, borderRadius: 8, marginTop: 8 }}>
                {JSON.stringify(r.raw, null, 2)}
              </pre>
            </details>
          </div>
        </div>

        <div className="rail">
          <div className="card rail-card">
            <div className="sec-label">资源信息</div>
            <div className="meta-list">
              <div className="meta-row"><span className="meta-k">平台 ID</span><span className="meta-v mono">{r.id || "—"}</span></div>
              <div className="meta-row"><span className="meta-k">库内 pk</span><span className="meta-v mono">#{r.pk}</span></div>
              <div className="meta-row"><span className="meta-k">类型</span><span className="meta-v">{t.label} <span className="sub mono">({r.resource_type})</span></span></div>
              <div className="meta-row"><span className="meta-k">发布时间</span><span className="meta-v">{r.created ? `${fmtDate(r.created)} ${fmtTime(r.created)}` : "—"}</span></div>
              <div className="meta-row"><span className="meta-k">首次捕获</span><span className="meta-v">{fmtDate(r.first_seen_at)}</span></div>
              <div className="meta-row"><span className="meta-k">最近捕获</span><span className="meta-v">{fmtDate(r.last_seen_at)}</span></div>
              <div className="meta-row"><span className="meta-k">捕获次数</span><span className="meta-v num">{r.capture_count}</span></div>
              <div className="meta-row"><span className="meta-k">产出 / 评论</span><span className="meta-v num">{r.output_count ?? 0} / {r.comment_count ?? 0}</span></div>
            </div>
          </div>
          {conditions.length > 0 && (
            <div className="card rail-card">
              <div className="sec-label">采集条件（conditions）</div>
              <div className="meta-list">
                {conditions.map(([k, v]) => (
                  <div className="meta-row" key={k}>
                    <span className="meta-k">{k}</span>
                    <span className="meta-v">{typeof v === "string" ? v : JSON.stringify(v)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {r.url && (
            <div className="card rail-card">
              <div className="sec-label">原文链接</div>
              <a className="linkline" href={r.url} target="_blank" rel="noreferrer">
                <IconExternal size={13} />
                <span className="mono" style={{ fontSize: 11.5, wordBreak: "break-all", whiteSpace: "normal" }}>{r.url}</span>
              </a>
            </div>
          )}
          {metrics.length > 0 && (
            <div className="card rail-card">
              <div className="sec-label">数据指标</div>
              <div className="meta-list">
                {metrics.map(m => (
                  <div className="meta-row" key={m.key}>
                    <span className="meta-k">{m.label}</span>
                    <span className="meta-v metric">{fmtNum(r.analytics?.[m.key] ?? 0)}</span>
                  </div>
                ))}
              </div>
            </div>
          )}
          {metrics.length > 0 && (
            <div className="card rail-card">
              <div className="sec-label">增长历史</div>
              {hasHistory ? (
                <div style={{ marginTop: 4 }}>
                  <HistoryChart history={r.history!} metrics={metrics} />
                </div>
              ) : (
                <div className="card-hint" style={{ marginTop: 8 }}>还没有快照 · 再次抓取该资源后会记录增长</div>
              )}
            </div>
          )}
        </div>
      </div>

      {confirmDel && (
        <ConfirmDialog
          title={`删除资源 #${r.pk}`}
          hint="删除后不可恢复：资源行、增长快照、话题标签一并清除，谱系数组中的引用同步移除"
          confirmText="删除"
          danger
          busy={deleting}
          onConfirm={() => doDelete(r.pk)}
          onCancel={() => setConfirmDel(false)}
        >
          <div className="confirm-del">
            将删除 <b>{t.label} · {p.label}</b> 这 1 条资源
            {((r.output_count ?? 0) + (r.comment_count ?? 0)) > 0 && (
              <>
                <div style={{ marginTop: 8 }}>
                  它挂有 {r.output_count} 条产出、{r.comment_count} 条评论（直接关联）。
                </div>
                <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 10, cursor: "pointer", color: "var(--text)" }}>
                  <input type="checkbox" checked={cascade} onChange={e => setCascade(e.target.checked)} />
                  连同全部产出与评论（含其后代，递归）一起删除
                </label>
                {cascade && (
                  <div className="card-hint" style={{ marginTop: 6 }}>
                    勾选后递归删除 output_ids / comment_ids 的整个闭包；不勾选则保留它们，仅从其谱系中摘除本资源
                  </div>
                )}
              </>
            )}
          </div>
        </ConfirmDialog>
      )}

      {/* 重新获取弹层：refetch 解析结果预填参数，自动串 run → action → close */}
      {refetchOpen && refetchActor && plan && (
        <RunModal
          actor={refetchActor}
          profiles={refetchProfiles}
          initial={{ url: plan.url, params: plan.params }}
          auto={{ action: plan.action }}
          onClose={() => setRefetchOpen(false)}
          onDone={page.reload}
        />
      )}
    </div>
  );
}
