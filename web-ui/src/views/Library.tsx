// 资源库：平台筛选 + 搜索（防抖）+ 排序 + 分页；行点击进详情 /resources/{pk}
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api/client";
import { useApi } from "../hooks/useApi";
import { platformMeta, PLATFORMS } from "../lib/platforms";
import { fmtNum, relTime } from "../lib/format";
import { Empty, Loading, ErrorState } from "../components/ui";
import { IconSearch, IconHeart, IconReply, IconEye, IconDatabase, IconExternal } from "../components/icons";

const LIMIT = 50;
const SORTS = [
  { id: "last_seen", label: "最近捕获" },
  { id: "created", label: "发布时间" },
  { id: "likes", label: "点赞最多" },
  { id: "views", label: "浏览最多" },
];

export function Library() {
  const nav = useNavigate();
  const [platform, setPlatform] = useState("");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState("last_seen");
  const [offset, setOffset] = useState(0);

  useEffect(() => {
    const t = setTimeout(() => { setQ(qInput.trim()); setOffset(0); }, 300);
    return () => clearTimeout(t);
  }, [qInput]);

  const page = useApi(
    () => api.resources({ platform: platform || undefined, q: q || undefined, sort, limit: LIMIT, offset }),
    [platform, q, sort, offset],
  );
  const items = page.data?.items ?? [];
  const total = page.data?.total ?? 0;

  const switchPlatform = (p: string) => { setPlatform(p); setOffset(0); };

  return (
    <div className="view-wrap fade-in" data-screen-label="资源库">
      <div className="topbar">
        <div>
          <div className="topbar-title">资源库</div>
          <div className="topbar-sub">共 {fmtNum(total)} 条资源 · SQLite 全局去重，重复抓取只更新指标</div>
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

        {page.error ? <ErrorState error={page.error} onRetry={page.reload} />
          : !page.data ? <Loading />
          : items.length === 0 ? (
            <Empty icon={<IconDatabase size={26} />}>
              没有匹配的资源{q || platform ? " · 换个筛选条件试试" : " · 运行一个能力开始采集"}
            </Empty>
          ) : (
            <>
              <div className="res-list">
                {items.map(r => {
                  const p = platformMeta(r.platform);
                  const author = r.author?.display_name || r.author?.name;
                  return (
                    <div className="res-row" key={r.pk} onClick={() => nav(`/resources/${r.pk}`)}>
                      <div className="res-main">
                        <div className="res-meta">
                          <span className="pchip tinted" style={{ ["--pc" as string]: p.color }}>
                            <span className="dot" style={{ background: p.color }}></span>{p.label}
                          </span>
                          <span className="sub">{r.resource_type}</span>
                          {author && <span className="author">@{author}</span>}
                          <span>·</span>
                          <span>{relTime(r.last_seen_at)}捕获</span>
                        </div>
                        <div className="res-content">{r.content?.slice(0, 160) || r.description || r.id}</div>
                        {r.hashtags?.length > 0 && (
                          <div className="res-tags">
                            {r.hashtags.slice(0, 5).map(h => <span className="tag" key={h}>#{h}</span>)}
                          </div>
                        )}
                      </div>
                      <div className="res-side">
                        <div className="res-stats">
                          {r.analytics?.views > 0 && <span><IconEye size={13} />{fmtNum(r.analytics.views)}</span>}
                          {r.analytics?.likes > 0 && <span><IconHeart size={13} />{fmtNum(r.analytics.likes)}</span>}
                          {r.analytics?.replies > 0 && <span><IconReply size={13} />{fmtNum(r.analytics.replies)}</span>}
                        </div>
                        <div className="res-time">捕获 {r.capture_count} 次</div>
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
    </div>
  );
}
