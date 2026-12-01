// 资源详情：内容 + 指标 + 增长历史（analytics_history）+ 评论 + 原始 JSON
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta } from "../lib/platforms";
import { fmtNum, fmtDate, fmtTime } from "../lib/format";
import { Loading, ErrorState, Empty, CopyButton } from "../components/ui";
import { Sparkline } from "../components/charts";
import { IconBack, IconExternal, IconEye, IconHeart, IconReply, IconShare, IconBookmark, IconWeb } from "../components/icons";

function MetricCell({ label, value }: { label: string; value: number }) {
  return (
    <div className="eng-cell">
      <div className="eng-label">{label}</div>
      <div className="eng-value">{fmtNum(value)}</div>
    </div>
  );
}

export function ResourceDetail() {
  const { pk } = useParams();
  const page = useApi(() => api.resource(pk!), [pk]);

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
  const author = r.author?.display_name || r.author?.name;
  const likesSeries = (r.history ?? []).slice().reverse().map(h => h.like_count);
  // keyword 类型（如 Google Suggest）：无指标/评论，hashtags 里的 seed:xxx 是种子词血缘
  const isKeyword = r.resource_type === "keyword";
  const seed = r.hashtags?.find(h => h.startsWith("seed:"))?.slice(5) ?? null;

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
          <span className="badge ghost">{r.resource_type}</span>
        </div>
        <div className="topbar-actions mono" style={{ fontSize: 12, color: "var(--text-3)" }}>
          #{r.pk} <CopyButton text={String(r.pk)} doneMsg="已复制 pk" />
        </div>
      </div>

      <div className="detail-grid">
        <div className="card detail-main">
          <div className="author-line">
            <div className="avatar" style={{ background: p.color, color: "#fff", display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 650 }}>
              {(author ?? "?").slice(0, 1).toUpperCase()}
            </div>
            <div>
              <div className="author-name">{author ?? "未知作者"}</div>
              {r.author?.name && <div className="author-handle mono">@{r.author.name}</div>}
            </div>
          </div>
          <div className="detail-content">{r.content || r.description || "（无文本内容）"}</div>

          {isKeyword && seed && (
            <div className="detail-sec">
              <div className="sec-label">种子词血缘</div>
              <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
                <span className="tag" style={{ fontSize: 12.5, padding: "3px 10px" }}>种子：{seed}</span>
                <Link to={`/resources?q=${encodeURIComponent(seed)}`} className="card-hint" style={{ color: "var(--accent)" }}>
                  在资源库中搜索该种子 →
                </Link>
              </div>
              {r.description && <div className="card-hint" style={{ marginTop: 6 }}>{r.description}</div>}
            </div>
          )}

          {r.hashtags?.length > 0 && !(isKeyword && r.hashtags.every(h => h.startsWith("seed:"))) && (
            <div className="detail-sec">
              <div className="sec-label">话题标签</div>
              <div className="res-tags" style={{ marginTop: 0 }}>
                {r.hashtags.map(h => <span className="tag" key={h}>#{h}</span>)}
              </div>
            </div>
          )}

          {!isKeyword && (
            <div className="detail-sec">
              <div className="sec-label">数据指标</div>
              <div className="eng-grid" style={{ marginTop: 0 }}>
                <MetricCell label="浏览" value={r.analytics?.views ?? 0} />
                <MetricCell label="点赞" value={r.analytics?.likes ?? 0} />
                <MetricCell label="回复" value={r.analytics?.replies ?? 0} />
                <MetricCell label="分享" value={r.analytics?.shares ?? 0} />
                <MetricCell label="收藏" value={r.analytics?.bookmarks ?? 0} />
                <MetricCell label="引用" value={r.analytics?.references ?? 0} />
              </div>
            </div>
          )}

          {!isKeyword && (
            <div className="detail-sec">
              <div className="sec-label">增长历史 · 共 {r.history?.length ?? 0} 次快照（捕获 {r.capture_count} 次）</div>
            {r.history?.length > 1 && (
              <div style={{ margin: "4px 0 10px", display: "flex", alignItems: "center", gap: 10 }}>
                <span className="card-hint">点赞走势</span>
                <Sparkline data={likesSeries} color="var(--accent)" w={220} h={36} />
              </div>
            )}
            {r.history?.length > 0 ? (
              <div className="tbl-wrap">
                <table className="tbl compact">
                  <thead>
                    <tr>
                      <th>快照时间</th><th style={{ textAlign: "right" }}>浏览</th><th style={{ textAlign: "right" }}>点赞</th>
                      <th style={{ textAlign: "right" }}>回复</th><th style={{ textAlign: "right" }}>分享</th>
                      <th style={{ textAlign: "right" }}>收藏</th><th style={{ textAlign: "right" }}>引用</th>
                    </tr>
                  </thead>
                  <tbody>
                    {r.history.slice().reverse().map((h, i) => (
                      <tr key={i}>
                        <td className="sub">{fmtDate(h.captured_at)} {fmtTime(h.captured_at)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(h.view_count)}</td>
                        <td className="num" style={{ textAlign: "right", fontWeight: 600 }}>{fmtNum(h.like_count)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(h.reply_count)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(h.share_count)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(h.bookmark_count)}</td>
                        <td className="num" style={{ textAlign: "right" }}>{fmtNum(h.referenced_count)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <Empty>还没有快照 · 再次抓取该资源后会记录增长</Empty>}
            </div>
          )}

          {!isKeyword && (
            <div className="detail-sec">
              <div className="sec-label">评论 · {r.comments?.length ?? 0} 条</div>
              {r.comments?.length > 0 ? r.comments.map(c => (
                <div className="comment" key={c.comment_id}>
                  <div className="comment-head">
                    <span className="comment-author">{c.author_name ?? "匿名"}</span>
                    {c.like_count > 0 && <span className="sub" style={{ display: "inline-flex", alignItems: "center", gap: 3 }}><IconHeart size={11} />{fmtNum(c.like_count)}</span>}
                    {c.created_time && <span className="comment-time">{c.created_time}</span>}
                  </div>
                  <div className="comment-body">{c.content}</div>
                </div>
              )) : <Empty>没有抓取到评论</Empty>}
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
              <div className="meta-row"><span className="meta-k">平台 ID</span><span className="meta-v mono">{r.id}</span></div>
              <div className="meta-row"><span className="meta-k">库内 pk</span><span className="meta-v mono">#{r.pk}</span></div>
              <div className="meta-row"><span className="meta-k">类型</span><span className="meta-v">{r.resource_type}</span></div>
              <div className="meta-row"><span className="meta-k">发布时间</span><span className="meta-v">{r.created ? `${fmtDate(r.created)} ${fmtTime(r.created)}` : "—"}</span></div>
              <div className="meta-row"><span className="meta-k">首次捕获</span><span className="meta-v">{fmtDate(r.first_seen_at)}</span></div>
              <div className="meta-row"><span className="meta-k">最近捕获</span><span className="meta-v">{fmtDate(r.last_seen_at)}</span></div>
              <div className="meta-row"><span className="meta-k">捕获次数</span><span className="meta-v num">{r.capture_count}</span></div>
              {seed && <div className="meta-row"><span className="meta-k">种子词</span><span className="meta-v">{seed}</span></div>}
            </div>
          </div>
          {r.url && (
            <div className="card rail-card">
              <div className="sec-label">原文链接</div>
              <a className="linkline" href={r.url} target="_blank" rel="noreferrer">
                <IconExternal size={13} />
                <span className="mono" style={{ fontSize: 11.5, wordBreak: "break-all", whiteSpace: "normal" }}>{r.url}</span>
              </a>
            </div>
          )}
          {!isKeyword && (
            <div className="card rail-card">
              <div className="sec-label">指标一览</div>
            <div className="res-stats" style={{ flexDirection: "column", alignItems: "flex-start", gap: 8 }}>
              <span><IconEye size={13} /> 浏览 {fmtNum(r.analytics?.views ?? 0)}</span>
              <span><IconHeart size={13} /> 点赞 {fmtNum(r.analytics?.likes ?? 0)}</span>
              <span><IconReply size={13} /> 回复 {fmtNum(r.analytics?.replies ?? 0)}</span>
              <span><IconShare size={13} /> 分享 {fmtNum(r.analytics?.shares ?? 0)}</span>
              <span><IconBookmark size={13} /> 收藏 {fmtNum(r.analytics?.bookmarks ?? 0)}</span>
              <span><IconWeb size={13} /> 引用 {fmtNum(r.analytics?.references ?? 0)}</span>
            </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
