// 资源详情：谱系（父 → 本资源 → 产出 → 评论）+ 指标 + 增长历史 + 原始 JSON + 删除
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta } from "../lib/platforms";
import { typeMeta, metricsFor, type MetricKey } from "../lib/resourceTypes";
import { fmtNum, fmtDate, fmtTime } from "../lib/format";
import { Loading, ErrorState, Empty, CopyButton, ConfirmDialog } from "../components/ui";
import { Sparkline } from "../components/charts";
import { useToast } from "../components/Toast";
import { IconBack, IconExternal, IconEye, IconHeart, IconReply, IconShare, IconBookmark, IconWeb, IconTrash, IconEdit, IconTrend } from "../components/icons";
import type { ResourceSummary } from "../api/types";

/** MetricKey → analytics_history 快照列（蛇形，均为数值列）；历史表列 = 该类型的指标子集 */
const SNAP_COL: Record<MetricKey, "view_count" | "like_count" | "reply_count" | "share_count"
  | "bookmark_count" | "referenced_count" | "rank"> = {
  views: "view_count", likes: "like_count", replies: "reply_count",
  shares: "share_count", bookmarks: "bookmark_count", references: "referenced_count", rank: "rank",
};

function MetricCell({ label, value }: { label: string; value: number }) {
  return (
    <div className="eng-cell">
      <div className="eng-label">{label}</div>
      <div className="eng-value">{fmtNum(value)}</div>
    </div>
  );
}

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

/** 标签编辑弹层：chips 式（回车 / 逗号确认添加，点 × 删除） */
function TagEditorDialog({ pk, initial, busy, onSave, onClose }: {
  pk: number; initial: string[]; busy: boolean;
  onSave: (tags: string[]) => void; onClose: () => void;
}) {
  const [tags, setTags] = useState<string[]>(initial);
  const [input, setInput] = useState("");

  const addTag = (raw: string) => {
    const t = raw.replace(/[,，]/g, "").trim().replace(/^#+/, "").trim();
    if (t && !tags.includes(t)) setTags(prev => [...prev, t]);
    setInput("");
  };

  return (
    <div className="modal-scrim" onClick={busy ? undefined : onClose}>
      <div className="modal-card confirm-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="card-title">编辑标签 · #{pk}</div>
            <div className="card-hint">输入后回车或逗号确认；保存空列表 = 清空全部标签</div>
          </div>
        </div>
        <div className="modal-body">
          <div className="tag-edit-list">
            {tags.length > 0 ? tags.map((t, i) => (
              <span className="tag edit" key={t}>
                {t}
                <button onClick={() => setTags(prev => prev.filter((_, j) => j !== i))} title="移除">×</button>
              </span>
            )) : <span className="card-hint">暂无标签 · 在下方输入第一个</span>}
          </div>
          <div className="tag-input">
            <input value={input} placeholder="输入标签，回车添加…"
              onChange={e => {
                const v = e.target.value;
                if (/[，,]/.test(v)) addTag(v);
                else setInput(v);
              }}
              onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addTag(input); } }} />
          </div>
          <div className="card-hint">人工标签受保护：actor 再次抓取该资源抓到空标签时不会覆盖此修改（非空平台标签仍会覆盖）</div>
        </div>
        <div className="modal-foot">
          <button className="btn" onClick={onClose} disabled={busy}>取消</button>
          <button className="btn primary" onClick={() => onSave(tags)} disabled={busy}>
            {busy ? "保存中…" : tags.length ? `保存（${tags.length} 个）` : "保存（清空）"}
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
  const [tagEdit, setTagEdit] = useState(false);
  const [tagSaving, setTagSaving] = useState(false);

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

  const doSaveTags = async (resourcePk: number, tags: string[]) => {
    setTagSaving(true);
    try {
      await api.updateResource(resourcePk, { hashtags: tags });
      showToast(tags.length ? `已保存 ${tags.length} 个标签` : "已清空标签");
      setTagEdit(false);
      page.reload();
    } catch (e) {
      showToast(`保存失败：${(e as Error).message}`);
    } finally {
      setTagSaving(false);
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
  const metricCols = metrics.map(m => ({ m, col: SNAP_COL[m.key] }));
  const showLikesTrend = metrics.some(m => m.key === "likes");
  const author = r.author?.display_name || r.author?.name;
  const likesSeries = (r.history ?? []).slice().reverse().map(h => h.like_count);
  const conditions = Object.entries(r.conditions ?? {});
  const hasHistory = (r.history?.length ?? 0) > 0;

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
          <button className="btn sm danger" onClick={() => setConfirmDel(true)} disabled={deleting}>
            <IconTrash size={12} />删除
          </button>
        </div>
      </div>

      <div className="detail-grid">
        <div className="card detail-main">
          <div className="author-line">
            <div className="avatar" style={{ background: p.color, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 650 }}>
              {(author ?? "?").slice(0, 1).toUpperCase()}
            </div>
            <div>
              <div className="author-name">{author ?? `${t.label} · ${p.label}`}</div>
              {r.author?.name && <div className="author-handle mono">@{r.author.name}</div>}
            </div>
          </div>
          <div className="detail-content">{r.content || r.description || "（无文本内容）"}</div>

          {/* —— 谱系区块：父（反查一跳）→ 本资源 → 产出（output_ids）→ 评论（comment_ids）—— */}
          <div className="detail-sec">
            <div className="sec-label">谱系 · 产出的资源 {r.outputs?.length ?? 0} 条</div>
            {(r.parents?.length ?? 0) > 0 && (
              <div className="lineage-block">
                <div className="lineage-title">← 由以下资源产出（父）</div>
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
            {(r.parents?.length ?? 0) === 0 && (r.outputs?.length ?? 0) === 0 && (
              <Empty>暂无关联资源（输入只是导航地址时不建档）</Empty>
            )}
          </div>

          {(r.comments?.length ?? 0) > 0 && (
            <div className="detail-sec">
              <div className="sec-label">评论（comment_ids）· {r.comments.length} 条</div>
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

          <div className="detail-sec">
            <div className="sec-label" style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
              <span>话题标签</span>
              <button className="btn ghost sm" onClick={() => setTagEdit(true)}>
                <IconEdit size={12} />{r.hashtags?.length ? "编辑" : "添加"}
              </button>
            </div>
            {r.hashtags?.length > 0 ? (
              <div className="res-tags" style={{ marginTop: 0 }}>
                {r.hashtags.map(h => <span className="tag" key={h}>#{h}</span>)}
              </div>
            ) : (
              <Empty>暂无标签 · 点击"添加"打上人工标签（可用于分类整理）</Empty>
            )}
          </div>

          {metrics.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">数据指标</div>
              <div className="eng-grid" style={{ marginTop: 0 }}>
                {metrics.map(m => <MetricCell key={m.key} label={m.label} value={r.analytics?.[m.key] ?? 0} />)}
              </div>
            </div>
          )}

          {metrics.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">增长历史 · 共 {r.history?.length ?? 0} 次快照（捕获 {r.capture_count} 次）</div>
            {hasHistory && showLikesTrend && (r.history?.length ?? 0) > 1 && (
              <div style={{ margin: "4px 0 10px", display: "flex", alignItems: "center", gap: 10 }}>
                <span className="card-hint">点赞走势</span>
                <Sparkline data={likesSeries} color="var(--accent)" w={220} h={36} />
              </div>
            )}
            {hasHistory ? (
              <div className="tbl-wrap">
                <table className="tbl compact">
                  <thead>
                    <tr>
                      <th>快照时间</th>
                      {metricCols.map(({ m }) => (
                        <th key={m.key} style={{ textAlign: "right" }}>{m.label}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {r.history.slice().reverse().map((h, i) => (
                      <tr key={i}>
                        <td className="sub">{fmtDate(h.captured_at)} {fmtTime(h.captured_at)}</td>
                        {metricCols.map(({ m, col }) => (
                          <td key={m.key} className="num"
                              style={{ textAlign: "right", fontWeight: m.key === "likes" ? 600 : undefined }}>
                            {fmtNum(h[col])}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty>还没有快照 · 再次抓取该资源后会记录增长</Empty>}
            </div>
          )}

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
              <div className="sec-label">指标一览</div>
              <div className="res-stats" style={{ flexDirection: "column", alignItems: "flex-start", gap: 8 }}>
                {metrics.map(m => (
                  <span key={m.key}>
                    {m.key === "views" ? <IconEye size={13} /> : m.key === "likes" ? <IconHeart size={13} />
                      : m.key === "replies" ? <IconReply size={13} /> : m.key === "shares" ? <IconShare size={13} />
                      : m.key === "bookmarks" ? <IconBookmark size={13} /> : m.key === "rank" ? <IconTrend size={13} />
                      : <IconWeb size={13} />}
                    {" "}{m.label} {fmtNum(r.analytics?.[m.key] ?? 0)}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {tagEdit && (
        <TagEditorDialog
          pk={r.pk}
          initial={r.hashtags ?? []}
          busy={tagSaving}
          onSave={tags => doSaveTags(r.pk, tags)}
          onClose={() => setTagEdit(false)}
        />
      )}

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
    </div>
  );
}
