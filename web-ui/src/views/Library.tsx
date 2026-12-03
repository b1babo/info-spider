// 资源库：平台 × 类型双维筛选 + 搜索（防抖）+ 排序 + 分页；行点击进详情 /resources/{pk}，行内可删除
import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta, PLATFORMS } from "../lib/platforms";
import { typeMeta, metricsFor, RESOURCE_TYPES } from "../lib/resourceTypes";
import { fmtNum, relTime } from "../lib/format";
import { Empty, Loading, ErrorState, ConfirmDialog } from "../components/ui";
import { IconSearch, IconHeart, IconReply, IconEye, IconDatabase, IconExternal, IconTrash } from "../components/icons";
import { Sparkline } from "../components/charts";
import { ExportMenu } from "../components/ExportMenu";
import { useToast } from "../components/Toast";
import type { ResourceSummary } from "../api/types";

const LIMIT = 50;
const SORTS = [
  { id: "last_seen", label: "最近捕获" },
  { id: "created", label: "发布时间" },
  { id: "likes", label: "点赞最多" },
  { id: "views", label: "浏览最多" },
];

export function Library() {
  const nav = useNavigate();
  // 深链排序（如总览"查看更多"的 /resources?sort=likes）；非法值回落默认
  const [sp] = useSearchParams();
  const spSort = sp.get("sort");
  const [platform, setPlatform] = useState("");
  const [resourceType, setResourceType] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState(SORTS.some(s => s.id === spSort) ? spSort! : "last_seen");
  const [fsFrom, setFsFrom] = useState("");   // 高级筛选：入库时间范围（date input）
  const [fsTo, setFsTo] = useState("");
  const [hasOut, setHasOut] = useState(false); // 谱系维度：只看有产出/评论的资源
  const [hasCmt, setHasCmt] = useState(false);
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => { setQ(qInput.trim()); setOffset(0); }, 300);
    return () => clearTimeout(t);
  }, [qInput]);

  const page = useApi(
    () => api.resources({ platform: platform || undefined, resource_type: resourceType || undefined,
                          q: q || undefined, sort, limit: LIMIT, offset,
                          first_seen_after: fsFrom || undefined, first_seen_before: fsTo || undefined,
                          has_outputs: hasOut || undefined, has_comments: hasCmt || undefined }),
    [platform, resourceType, q, sort, offset, fsFrom, fsTo, hasOut, hasCmt],
  );
  const items = page.data?.items ?? [];
  const total = page.data?.total ?? 0;

  const { showToast } = useToast();
  const [delTarget, setDelTarget] = useState<ResourceSummary | null>(null);
  const [deleting, setDeleting] = useState(false);

  const doDelete = async () => {
    if (!delTarget) return;
    setDeleting(true);
    try {
      const res = await api.deleteResource(delTarget.pk, false);
      showToast(`已删除 ${res.count} 条资源`);
      setDelTarget(null);
      // 当前页删空且不在第一页 → 回退一页，避免停在空白页
      if (items.length === 1 && offset > 0) setOffset(offset - LIMIT);
      page.reload();
    } catch (e) {
      showToast(`删除失败：${(e as Error).message}`);
    } finally {
      setDeleting(false);
    }
  };

  const switchPlatform = (p: string) => { setPlatform(p); setOffset(0); };
  const switchType = (t: string) => { setResourceType(t); setOffset(0); };

  return (
    <div className="view-wrap fade-in" data-screen-label="资源库">
      <div className="topbar">
        <div>
          <div className="topbar-title">资源库</div>
          <div className="topbar-sub">共 {fmtNum(total)} 条资源 · SQLite 全局去重，重复抓取只更新指标</div>
        </div>
        <div className="topbar-actions">
          <ExportMenu
            filters={{ platform: platform || undefined, resource_type: resourceType || undefined,
                       q: q || undefined, sort,
                       first_seen_after: fsFrom || undefined, first_seen_before: fsTo || undefined,
                       has_outputs: hasOut || undefined, has_comments: hasCmt || undefined }}
            count={total} />
        </div>
      </div>

      <div className="card">
        <div className="filterbar">
          <button className={"chip-toggle" + (platform === "" ? " on" : "")} onClick={() => switchPlatform("")}>全部</button>
          {PLATFORMS.map(p => (
            <button key={p.id} className={"chip-toggle" + (platform === p.id ? " on" : "")}
              onClick={() => switchPlatform(p.id)}>
              <span className="cdot" style={{ background: p.color }}></span>{p.label}
            </button>
          ))}
        </div>
        <div className="filterbar" style={{ borderTop: "1px dashed var(--border)", paddingTop: 10 }}>
          <button className={"chip-toggle" + (resourceType === "" ? " on" : "")} onClick={() => switchType("")}>全部类型</button>
          {RESOURCE_TYPES.map(t => (
            <button key={t.id} className={"chip-toggle" + (resourceType === t.id ? " on" : "")}
              onClick={() => switchType(t.id)}>
              {t.label}
            </button>
          ))}
          <div className="filter-sep"></div>
          <select className="select" value={sort} onChange={e => { setSort(e.target.value); setOffset(0); }}>
            {SORTS.map(s => <option key={s.id} value={s.id}>按{s.label}</option>)}
          </select>
          <div className="search-box" style={{ marginLeft: "auto" }}>
            <span className="s-ico"><IconSearch size={14} /></span>
            <input placeholder="搜内容 / 作者 / 标签…" value={qInput}
              onChange={e => setQInput(e.target.value)} />
          </div>
        </div>
        {/* —— 高级筛选行：入库时间范围 + 谱系维度（对应 API first_seen_after/before · has_outputs/has_comments）—— */}
        <div className="filterbar" style={{ borderTop: "1px dashed var(--border)", paddingTop: 10 }}>
          <span className="filter-label">入库时间</span>
          <input type="date" className="date-input" value={fsFrom}
                 onChange={e => { setFsFrom(e.target.value); setOffset(0); }} />
          <span className="filter-label">至</span>
          <input type="date" className="date-input" value={fsTo}
                 onChange={e => { setFsTo(e.target.value); setOffset(0); }} />
          <div className="filter-sep"></div>
          <button className={"chip-toggle" + (hasOut ? " on" : "")} title="只看产出过其他资源的（词谱系中的父资源）"
                  onClick={() => { setHasOut(!hasOut); setOffset(0); }}>有产出</button>
          <button className={"chip-toggle" + (hasCmt ? " on" : "")} title="只看挂有评论的资源"
                  onClick={() => { setHasCmt(!hasCmt); setOffset(0); }}>有评论</button>
          {(fsFrom || fsTo || hasOut || hasCmt) && (
            <button className="btn ghost" style={{ height: 26, fontSize: 12, marginLeft: "auto" }}
                    onClick={() => { setFsFrom(""); setFsTo(""); setHasOut(false); setHasCmt(false); setOffset(0); }}>
              清除筛选
            </button>
          )}
        </div>

        {page.error ? <ErrorState error={page.error} onRetry={page.reload} />
          : !page.data ? <Loading />
          : items.length === 0 ? (
            <Empty icon={<IconDatabase size={26} />}>
              没有匹配的资源{q || platform || resourceType || fsFrom || fsTo || hasOut || hasCmt ? " · 换个筛选条件试试" : " · 运行一个能力开始采集"}
            </Empty>
          ) : (
            <>
              <div className="res-list">
                {items.map(r => {
                  const p = platformMeta(r.platform);
                  const t = typeMeta(r.resource_type);
                  const metrics = metricsFor(r.resource_type);
                  const author = r.author?.display_name || r.author?.name;
                  return (
                    <div className="res-row" key={r.pk} role="link" tabIndex={0}
                         onClick={() => nav(`/resources/${r.pk}`)}
                         onKeyDown={e => { if (e.key === "Enter") nav(`/resources/${r.pk}`); }}>
                      {/* 行首平台色块（设计稿 PlatformMark）：26×26 色底 + 平台缩写，一眼分平台 */}
                      <span className="pmark" title={p.label}
                            style={{ width: 26, height: 26, borderRadius: 7, background: p.color, fontSize: 13 }}>
                        {p.mark}
                      </span>
                      <div className="res-main">
                        <div className="res-meta">
                          <span className="pchip tinted" style={{ ["--pc" as string]: p.color }}>
                            <span className="dot" style={{ background: p.color }}></span>{p.label}
                          </span>
                          <span className="badge ghost">{t.label}</span>
                          {author && <span className="author">@{author}</span>}
                          <span>·</span>
                          <span>{relTime(r.last_seen_at)}捕获</span>
                        </div>
                        <div className="res-content">{r.content || r.description || r.id}</div>
                        {r.hashtags?.length > 0 && (
                          <div className="res-tags">
                            {r.hashtags.slice(0, 5).map(h => <span className="tag" key={h}>#{h}</span>)}
                          </div>
                        )}
                      </div>
                      <div className="res-side">
                        <div className="res-stats">
                          {/* 词类资源优先展示产出数/评论数（关系①②） */}
                          {r.output_count > 0 && <span title="产出资源数"><IconReply size={13} />产出 {fmtNum(r.output_count)}</span>}
                          {r.comment_count > 0 && <span title="评论数"><IconReply size={13} />评论 {fmtNum(r.comment_count)}</span>}
                          {metrics.map(m => {
                            const v = r.analytics?.[m.key] ?? 0;
                            if (v <= 0 && metrics.length > 2) return null;
                            return <span key={m.key}>{m.key === "views" ? <IconEye size={13} /> : m.key === "likes" ? <IconHeart size={13} /> : <IconReply size={13} />}{m.label} {fmtNum(v)}</span>;
                          })}
                        </div>
                        {/* 点赞增长迷你折线（likes_history 来自列表接口附带） */}
                        {(r.likes_history ?? []).some(v => v > 0) && (
                          <div title="点赞增长（多次抓取历史）">
                            <Sparkline data={r.likes_history!} color={p.color} w={64} h={18} />
                          </div>
                        )}
                        <div className="res-time" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          捕获 {r.capture_count} 次
                          <button className="btn ghost sm" title="删除该资源"
                            onClick={e => { e.stopPropagation(); setDelTarget(r); }}>
                            <IconTrash size={12} />
                          </button>
                        </div>
                        {r.url && (
                          <a className="res-time" href={r.url} target="_blank" rel="noreferrer"
                            onClick={e => e.stopPropagation()}
                            style={{ display: "inline-flex", alignItems: "center", gap: 4, color: "var(--accent)" }}>
                            原文 <IconExternal size={12} />
                          </a>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="pager">
                <span className="pager-info">
                  第 {offset + 1}–{offset + items.length} 条 · 共 {fmtNum(total)} 条
                </span>
                <div className="pager-btns">
                  <button className="pg-btn" disabled={offset === 0}
                    onClick={() => setOffset(Math.max(0, offset - LIMIT))}>上一页</button>
                  <button className="pg-btn" disabled={offset + LIMIT >= total}
                    onClick={() => setOffset(offset + LIMIT)}>下一页</button>
                </div>
              </div>
            </>
          )}
      </div>

      {delTarget && (
        <ConfirmDialog
          title={`删除资源 #${delTarget.pk}`}
          hint="删除后不可恢复；如需连产出/评论一起删，请进资源详情页勾选级联"
          confirmText="删除"
          danger
          busy={deleting}
          onConfirm={doDelete}
          onCancel={() => setDelTarget(null)}
        >
          <div className="confirm-del">
            将删除 <b>{typeMeta(delTarget.resource_type).label} · {platformMeta(delTarget.platform).label}</b>：
            <div style={{ marginTop: 6 }}>
              {(delTarget.content || delTarget.description || delTarget.id || "").slice(0, 120) || "（无文本内容）"}
            </div>
          </div>
        </ConfirmDialog>
      )}
    </div>
  );
}
