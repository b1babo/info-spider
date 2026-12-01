// ============ 应用入口：路由 / 视图 / 状态 ============
const { useState, useEffect, useMemo, useCallback } = React;
const PAGE_SIZE = 10;

// ---------- History 路由：真实路径 URL ↕ route 双向同步（刷新/分享/前进后退不丢） ----------
function encodeRoute(route) {
  switch (route.name) {
    case "library":  return "/resources" + (route.sort ? "?sort=" + route.sort : "");  // 列表与详情同前缀，同 /sessions 模式，亦对齐 API
    case "detail":   return "/resources/" + route.pk;
    case "actors":   return "/actors";
    case "sessions": return "/sessions";
    case "session":  return "/sessions/" + route.sid;
    case "profiles": return "/profiles";
    default:         return "/";   // 总览即根路径
  }
}

function parsePath(path) {
  const [p, query] = path.split("?");
  const qs = new URLSearchParams(query || "");
  const seg = p.split("/").filter(Boolean);
  // /resources 列表，/resources/{pk} 详情（/library 保留为旧别名）
  if (seg[0] === "resources" || seg[0] === "library") {
    if (seg[0] === "resources" && seg[1]) {
      const n = Number(seg[1]);  // 数据里 pk 是数字，深链进来是字符串，需转换
      return { name: "detail", pk: Number.isNaN(n) ? seg[1] : n };
    }
    return { name: "library", sort: qs.get("sort") || undefined };
  }
  if (seg[0] === "actors")     return { name: "actors" };
  if (seg[0] === "sessions")   return seg[1] ? { name: "session", sid: seg[1] } : { name: "sessions" };
  if (seg[0] === "profiles")   return { name: "profiles" };
  return { name: "overview" };
}

// ---------- 侧栏 ----------
function Sidebar({ route, go, stats, sessions }) {
  const groups = [
    { label: "数据", items: [
      { key: "overview", icon: <IconHome size={15} />, label: "总览" },
      { key: "library", icon: <IconDatabase size={15} />, label: "资源库", count: stats.total },
    ]},
    { label: "采集", items: [
      { key: "actors", icon: <IconBlocks size={15} />, label: "能力", count: ACTORS.length },
      { key: "sessions", icon: <IconTasks size={15} />, label: "会话", count: sessions.length },
    ]},
    { label: "系统", items: [
      { key: "profiles", icon: <IconPlug size={15} />, label: "连接", count: PROFILES.length },
    ]},
  ];
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">IS</div>
        <div>
          <div className="brand-name">Info-Spider</div>
          <div className="brand-sub">控制台</div>
        </div>
      </div>
      {groups.map(g => (
        <nav className="nav" key={g.label}>
          <div className="nav-label">{g.label}</div>
          {g.items.map(it => (
            <button key={it.key}
              className={"nav-item" + (route.name === it.key || (route.name === "detail" && it.key === "library") || (route.name === "session" && it.key === "sessions") ? " active" : "")}
              onClick={() => go({ name: it.key })}>
              {it.icon}{it.label}
              {it.count != null && <span className="count num">{it.count}</span>}
            </button>
          ))}
        </nav>
      ))}
      <div className="sidebar-foot">
        <div className="foot-line"><span className="dot on"></span>服务器 · <span className="mono">127.0.0.1:7666</span></div>
        <div className="foot-line"><IconDatabase size={12} />SQLite · <span className="mono">spider.db</span></div>
      </div>
    </aside>
  );
}

// ---------- 导出菜单 ----------
function ExportButton({ count, onExport }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="menu-anchor">
      <button className="btn" onClick={() => setOpen(!open)}>
        <IconDownload size={14} />导出
      </button>
      <Menu open={open} onClose={() => setOpen(false)} items={[
        { icon: <IconCopy size={13} />, label: "下载 JSON", hint: count + " 条", onClick: () => onExport("JSON", count) },
        { icon: <IconDownload size={13} />, label: "下载 CSV", hint: count + " 条", onClick: () => onExport("CSV", count) },
      ]} />
    </div>
  );
}

// ---------- 总览 ----------
function OverviewView({ go, openResource, onExport, sessions, runs }) {
  const stats = useMemo(() => computeStats(RESOURCES), []);
  const series = useMemo(() => buildDailySeries(RESOURCES, 30), []);
  const platformRows = useMemo(() =>
    PLATFORMS.map(p => ({
      id: p.id, label: p.name, color: p.color,
      value: series.byPlatform[p.id].reduce((s, v) => s + v, 0),
    })).filter(r => r.value > 0).sort((a, b) => b.value - a.value)
  , [series]);
  const weekDelta = stats.weekDelta;
  const latestRun = useMemo(() =>
    [...runs].sort((a, b) => b.started.localeCompare(a.started))[0], [runs]);

  return (
    <div className="view-wrap fade-in" data-screen-label="总览">
      <div className="topbar">
        <div>
          <div className="topbar-title">总览</div>
          <div className="topbar-sub">数据更新于 {relTime(latestRun.started)} · 数据库 <span className="mono" style={{ fontSize: 11.5 }}>spider.db</span></div>
        </div>
        <div className="topbar-actions">
          <ExportButton count={stats.total} onExport={onExport} />
        </div>
      </div>

      <div className="stat-grid">
        <StatCard label="资源总数" value={stats.total} unit="条" spark={series.total} />
        <StatCard label="本周入库" value={stats.thisWeek} unit="条"
          delta={weekDelta} deltaNote="较上周" />
        <StatCard label="累计点赞" value={fmtNum(stats.likes)} spark={series.total} sparkColor="oklch(58% 0.13 155)" />
        <StatCard label="活跃会话" value={sessions.length} unit={"个"}
          deltaNote={"共 " + ACTORS.length + " 个能力可运行"} />
      </div>

      <div className="grid-3">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">入库趋势</div>
              <div className="card-hint">近 30 天 · 按抓取入库时间（first_seen_at）统计</div>
            </div>
            <div className="legend">
              {platformRows.slice(0, 4).map(r => (
                <span key={r.id}><span className="lg-dot" style={{ background: r.color }}></span>{r.label}</span>
              ))}
            </div>
          </div>
          <div style={{ padding: "8px 12px 6px" }}>
            <DailyStackChart series={series} />
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div className="card-title">平台分布</div>
            <div className="card-hint">资源总数</div>
          </div>
          <HBars rows={platformRows} />
        </div>
      </div>

      <div className="grid-3b">
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">最近执行</div>
              <div className="card-hint">每次 action 执行的记录 · 对应 action_runs 表</div>
            </div>
            <button className="btn ghost" style={{ height: 26, fontSize: 12 }} onClick={() => go({ name: "sessions" })}>
              运行历史<IconArrowRight size={13} />
            </button>
          </div>
          <div style={{ marginTop: 8 }}>
            <ActionRunsTable runs={runs} limit={6} />
          </div>
        </div>
        <div className="card">
          <div className="card-head">
            <div className="card-title">高互动资源</div>
            <button className="btn ghost" style={{ height: 26, fontSize: 12 }} onClick={() => go({ name: "library", sort: "likes" })}>
              查看更多<IconArrowRight size={13} />
            </button>
          </div>
          <div style={{ marginTop: 8 }}>
            <TopResources resources={RESOURCES} onOpen={openResource} />
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- 资源库 ----------
function LibraryView({ filters, setFilters, openResource, onExport, initialSort }) {
  const [page, setPage] = useState(0);

  const filtered = useMemo(() => {
    let rs = RESOURCES;
    if (filters.platforms.length > 0) rs = rs.filter(r => filters.platforms.includes(r.platform));
    if (filters.actor !== "all") rs = rs.filter(r => r.actor === filters.actor);
    if (filters.range !== "all") {
      const days = filters.range === "today" ? 1 : parseInt(filters.range, 10);
      const min = NOW.getTime() - days * 86400000;
      rs = rs.filter(r => new Date(r.firstSeen).getTime() >= min);
    }
    if (filters.q) {
      const q = filters.q.toLowerCase();
      rs = rs.filter(r =>
        r.content.toLowerCase().includes(q) ||
        (r.description || "").toLowerCase().includes(q) ||
        r.author.name.toLowerCase().includes(q) ||
        r.actor.toLowerCase().includes(q));
    }
    const sorters = {
      recent_seen: (a, b) => b.firstSeen.localeCompare(a.firstSeen),
      recent_created: (a, b) => (b.created || "").localeCompare(a.created || ""),
      likes: (a, b) => b.analytics.likes - a.analytics.likes,
      replies: (a, b) => b.analytics.replies - a.analytics.replies,
    };
    rs = [...rs].sort(sorters[filters.sort] || sorters.recent_seen);
    return rs;
  }, [filters]);

  useEffect(() => { setPage(0); }, [filters]);
  useEffect(() => { if (initialSort) setFilters(f => ({ ...f, sort: initialSort })); }, []);

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const view = filtered.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE);

  const togglePlatform = (pid) => setFilters(f => ({
    ...f,
    platforms: f.platforms.includes(pid) ? f.platforms.filter(x => x !== pid) : [...f.platforms, pid],
  }));

  return (
    <div className="view-wrap fade-in" data-screen-label="资源库">
      <div className="topbar">
        <div>
          <div className="topbar-title">资源库</div>
          <div className="topbar-sub">共 <span className="num">{filtered.length}</span> 条资源 · 来源 spider.db</div>
        </div>
        <div className="topbar-actions">
          <ExportButton count={filtered.length} onExport={onExport} />
        </div>
      </div>

      <div className="card">
        <div className="filterbar">
          <div className="search-box">
            <span className="s-ico"><IconSearch size={14} /></span>
            <input placeholder="搜索内容、作者、能力…" value={filters.q}
              onChange={e => setFilters(f => ({ ...f, q: e.target.value }))} />
          </div>
          <div className="filter-sep"></div>
          {PLATFORMS.map(p => (
            <button key={p.id}
              className={"chip-toggle" + (filters.platforms.includes(p.id) ? " on" : "")}
              onClick={() => togglePlatform(p.id)}>
              {filters.platforms.includes(p.id)
                ? <span className="cdot" style={{ background: "#fff" }}></span>
                : <span className="cdot" style={{ background: p.color }}></span>}
              {p.name}
            </button>
          ))}
          <div className="filter-sep"></div>
          <select className="select" value={filters.actor} onChange={e => setFilters(f => ({ ...f, actor: e.target.value }))}>
            <option value="all">全部能力</option>
            {ACTORS.map(a => <option key={a.name} value={a.name}>{a.name}</option>)}
          </select>
          <select className="select" value={filters.range} onChange={e => setFilters(f => ({ ...f, range: e.target.value }))}>
            <option value="all">全部时间</option>
            <option value="1">今天入库</option>
            <option value="7">近 7 天</option>
            <option value="30">近 30 天</option>
          </select>
          <select className="select" value={filters.sort} onChange={e => setFilters(f => ({ ...f, sort: e.target.value }))}>
            <option value="recent_seen">最新入库</option>
            <option value="recent_created">最新发布</option>
            <option value="likes">最多点赞</option>
            <option value="replies">最多回复</option>
          </select>
        </div>

        {view.length > 0
          ? <div className="res-list">{view.map(r => <ResourceRow key={r.pk} r={r} onOpen={openResource} />)}</div>
          : <div className="empty">
              <div className="e-ico"><IconInbox size={28} /></div>
              没有匹配的资源，试试放宽筛选条件
            </div>}

        {filtered.length > 0 && (
          <div className="pager">
            <div className="pager-info">第 {page + 1} / {pages} 页 · 每页 {PAGE_SIZE} 条</div>
            <div className="pager-btns">
              <button className="pg-btn" disabled={page === 0} onClick={() => setPage(page - 1)}><IconBack size={13} />上一页</button>
              {Array.from({ length: pages }, (_, i) => i).filter(i => Math.abs(i - page) <= 1 || i === 0 || i === pages - 1)
                .map((i, idx, arr) => (
                  <React.Fragment key={i}>
                    {idx > 0 && arr[idx - 1] !== i - 1 && <span className="pager-info">…</span>}
                    <button className={"pg-btn" + (i === page ? " cur" : "")} onClick={() => setPage(i)}>{i + 1}</button>
                  </React.Fragment>
                ))}
              <button className="pg-btn" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>下一页<IconArrowRight size={13} /></button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

// ---------- 资源详情 ----------
function DetailView({ pk, goBack, onExport }) {
  const r = RESOURCES.find(x => x.pk === pk);
  if (!r) return null;
  const p = PLATFORM_MAP[r.platform];
  const a = r.analytics;
  const first = r.history[0];
  const last = r.history[r.history.length - 1];
  const hasEngagement = a.views > 0 || a.likes > 0 || a.replies > 0 || a.shares > 0;
  const metricLabels = r.platform === "gt" ? { views: "热度指数" } : null;

  const engCell = (label, cur, base, icon) => {
    const d = base > 0 ? Math.round(((cur - base) / base) * 100) : null;
    return (
      <div className="eng-cell" key={label}>
        <div className="eng-label">{label}</div>
        <div className="eng-value num">{cur > 0 ? fmtNum(cur) : "—"}</div>
        {d != null && d !== 0 &&
          <span className="eng-delta num" style={{ color: d > 0 ? "var(--green)" : "var(--red)" }}>
            {d > 0 ? "+" : ""}{d}%
          </span>}
      </div>
    );
  };

  return (
    <div className="view-wrap fade-in" data-screen-label="资源详情">
      <div className="topbar">
        <div className="topbar-actions" style={{ alignItems: "center" }}>
          <button className="btn ghost" onClick={goBack}><IconBack size={14} />返回</button>
          <div style={{ width: 1, height: 18, background: "var(--border)" }}></div>
          <PlatformChip pid={r.platform} />
          <span className="sub" style={{ fontSize: 12, color: "var(--text-3)" }}>来源能力 <b className="mono" style={{ color: "var(--text-2)", fontWeight: 560 }}>{r.actor}</b></span>
        </div>
        <div className="topbar-actions">
          <a href={r.url} target="_blank" rel="noreferrer" className="btn" style={{ textDecoration: "none" }}>
            <IconExternal size={13} />查看原文
          </a>
          <ExportButton count={1} onExport={onExport} />
        </div>
      </div>

      <div className="detail-grid">
        <div className="card detail-main">
          <div className="author-line">
            <div className="avatar" style={{ background: p.color }}>{r.author.name[0]}</div>
            <div style={{ flex: 1, minWidth: 0 }}>
              <div className="author-name">{r.author.name}</div>
              <div className="author-handle">{r.author.handle}</div>
            </div>
            <span style={{ fontSize: 12, color: "var(--text-3)", display: "inline-flex", alignItems: "center", gap: 5 }}>
              <IconClock size={13} />{fmtDate(r.created)}
            </span>
          </div>

          <div className="detail-content">{r.content}</div>
          {r.description && <div className="detail-content" style={{ color: "var(--text-2)", marginTop: 10 }}>{r.description}</div>}

          {r.media > 0 && (
            <div className="detail-sec">
              <div className="sec-label">媒体</div>
              <div className="media-ph">媒体附件 × {r.media} · 原型占位（实际渲染图片）</div>
            </div>
          )}

          {r.links && r.links.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">包含链接</div>
              {r.links.map((l, i) => (
                <div className="linkline" key={i}>
                  <IconWeb size={13} />
                  <span className="mono">{l.u}</span>
                  <IconArrowRight size={12} />
                  <a href={l.x.startsWith("http") ? l.x : "https://" + l.x} target="_blank" rel="noreferrer"
                    className="mono" style={{ color: "var(--accent)", textDecoration: "none" }}>{l.x}</a>
                </div>
              ))}
            </div>
          )}

          {r.hashtags && r.hashtags.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">标签</div>
              <div className="res-tags" style={{ marginTop: 0 }}>
                {r.hashtags.map(t => <span className="tag" key={t}>#{t}</span>)}
              </div>
            </div>
          )}

          {r.comments && r.comments.length > 0 && (
            <div className="detail-sec">
              <div className="sec-label">评论 · {r.comments.length}</div>
              {r.comments.map((c, i) => (
                <div className="comment" key={i}>
                  <div className="comment-head">
                    <span className="comment-author">{c.author}</span>
                    <span className="comment-time">{relTime(c.time)}</span>
                    <span className="comment-time num" style={{ marginLeft: "auto" }}>{c.likes > 0 && <span>♥ {c.likes}</span>}</span>
                  </div>
                  <div className="comment-body">{c.content}</div>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rail">
          <div className="card rail-card">
            <div className="card-title">增长趋势</div>
            <div className="card-hint" style={{ marginTop: 3 }}>
              来自 analytics_history 表 · 首次抓取 {fmtDate(first.t)}
            </div>
            <div style={{ marginTop: 12 }}>
              <HistoryChart history={r.history} metricLabels={metricLabels} />
            </div>
            {hasEngagement && (
              <div className="eng-grid">
                {engCell("浏览", a.views, first.views)}
                {engCell("点赞", a.likes, first.likes)}
                {engCell("回复", a.replies, first.replies)}
                {engCell("分享", a.shares, first.shares)}
                {engCell("收藏", a.bookmarks, first.bookmarks)}
                {engCell("抓取次数", r.history.length, r.history.length)}
              </div>
            )}
          </div>

          <div className="card rail-card">
            <div className="card-title">元信息</div>
            <div className="meta-list" style={{ marginTop: 12 }}>
              <div className="meta-row"><span className="meta-k">资源 ID</span><span className="meta-v mono">{r.id}</span></div>
              <div className="meta-row"><span className="meta-k">平台</span><span className="meta-v">{p.name}</span></div>
              <div className="meta-row"><span className="meta-k">来源能力</span><span className="meta-v mono">{r.actor}</span></div>
              <div className="meta-row"><span className="meta-k">发布时间</span><span className="meta-v">{fmtDate(r.created)}</span></div>
              <div className="meta-row"><span className="meta-k">首次抓取</span><span className="meta-v">{fmtDate(first.t)}</span></div>
              <div className="meta-row"><span className="meta-k">最近抓取</span><span className="meta-v">{relTime(last.t)}</span></div>
              <div className="meta-row"><span className="meta-k">抓取次数</span><span className="meta-v num">{r.history.length} 次</span></div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- 会话视图（列表：点行进入会话详情） ----------
function SessionsView({ sessions, showToast, go, openSession }) {
  return (
    <div className="view-wrap fade-in" data-screen-label="会话">
      <div className="topbar">
        <div>
          <div className="topbar-title">会话</div>
          <div className="topbar-sub">{sessions.length} 个活跃会话 · 点行进入详情调用 action · 会话不持久化，服务器重启即失效（数据无损）</div>
        </div>
        <div className="topbar-actions">
          <button className="btn primary" onClick={() => go({ name: "actors" })}><IconBlocks size={14} />运行能力</button>
        </div>
      </div>
      {sessions.length ? (
        <div className="card" style={{ padding: "4px 0 0" }}>
          <SessionTable sessions={sessions} openSession={openSession} showToast={showToast} />
        </div>
      ) : (
        <div className="card empty">
          <div className="e-ico"><IconInbox size={26} /></div>
          没有活跃会话 · 去「能力」页选一个 Actor 点「运行」，或 <button className="btn" style={{ height: 26, fontSize: 12, marginLeft: 6 }} onClick={() => go({ name: "actors" })}>前往能力页</button>
        </div>
      )}
    </div>
  );
}

// ---------- App ----------
function App() {
  const [route, setRoute] = useState(() => parsePath(window.location.pathname + window.location.search));
  const [filters, setFilters] = useState({ platforms: [], actor: "all", range: "all", sort: "recent_seen", q: "" });
  const [toast, setToast] = useState(null);
  const [sessions, setSessions] = useState(SESSIONS);
  const [runs, setRuns] = useState(ACTION_RUNS);
  const [runActor, setRunActor] = useState(null); // RunModal 打开时待运行的 actor
  const stats = useMemo(() => computeStats(RESOURCES), []);

  const showToast = useCallback((msg) => {
    setToast(msg);
    window.clearTimeout(showToast._t);
    showToast._t = window.setTimeout(() => setToast(null), 2200);
  }, []);

  const onExport = useCallback((fmt, n) => {
    showToast(`已导出 ${n} 条资源（${fmt}）`);
  }, [showToast]);

  const openResource = useCallback((r) => setRoute({ name: "detail", pk: r.pk }), []);
  const openActor = useCallback((name) => {
    setFilters(f => ({ ...f, actor: name }));
    setRoute({ name: "library" });
  }, []);
  const openSession = useCallback((sid) => setRoute({ name: "session", sid }), []);

  // 能力页「运行」→ 弹层 → 实例化为会话，跳到会话页
  const onRunSubmit = useCallback(({ actor, profile, url }) => {
    const sid = "sess_" + Math.random().toString(16).slice(2, 10);
    setSessions(list => [...list, {
      session_id: sid, actor: actor.name, profile: profile.name, mode: actor.mode,
      url: url || null, status: "running", created: NOW.toISOString(),
      actions_done: ["init"],
    }]);
    setRunActor(null);
    setRoute({ name: "session", sid });
    showToast(`已运行 ${actor.name} · 会话 ${sid}（init 完成）`);
  }, [showToast]);

  // 会话卡片「执行」→ 追加 action 记录 + 产生一条运行历史
  const onInvoke = useCallback((sid, action, params) => {
    const sess = sessions.find(s => s.session_id === sid);
    if (!sess) return;
    setSessions(list => list.map(s => s.session_id === sid
      ? { ...s, actions_done: [...s.actions_done, action] } : s));
    const added = Math.floor(Math.random() * 12) + (params && params.max ? 8 : 2);
    setRuns(list => [{
      id: Date.now(), actor: sess.actor, platform: "", session: sid, action,
      started: new Date(NOW.getTime() + (Date.now() % 60000)).toISOString(),
      dur: Math.floor(Math.random() * 40) + 3,
      total: added + Math.floor(Math.random() * 20), added,
      skipped: 0, status: "success",
    }, ...list]);
    showToast(`已执行 ${action} · 入库 +${added} 条`);
  }, [sessions, showToast]);

  // 关闭会话：actor.cleanup + 释放连接（数据即存即落库，无需额外保存）
  const onCloseSession = useCallback((sid) => {
    setSessions(list => list.filter(s => s.session_id !== sid));
    setRoute(r => (r.name === "session" && r.sid === sid) ? { name: "sessions" } : r);
    showToast(`会话 ${sid} 已关闭 · 连接已释放`);
  }, [showToast]);

  // route → URL（pushState 真实路径；同路径不重复压栈）
  useEffect(() => {
    const target = encodeRoute(route);
    if (window.location.pathname + window.location.search !== target) {
      window.history.pushState(null, "", target);
    }
  }, [route]);
  // 浏览器前进/后退/手动改 URL → route
  useEffect(() => {
    const onPop = () => setRoute(parsePath(window.location.pathname + window.location.search));
    window.addEventListener("popstate", onPop);
    return () => window.removeEventListener("popstate", onPop);
  }, []);

  useEffect(() => { window.scrollTo(0, 0); }, [route]);

  return (
    <div className="app">
      <Sidebar route={route} go={setRoute} stats={stats} sessions={sessions} />
      <main className="main">
        {route.name === "overview" && <OverviewView go={setRoute} openResource={openResource} onExport={onExport} sessions={sessions} runs={runs} />}
        {route.name === "library" && (
          <LibraryView filters={filters} setFilters={setFilters} openResource={openResource} onExport={onExport}
            initialSort={route.sort} />
        )}
        {route.name === "actors" && <ActorsView onRun={setRunActor} />}
        {route.name === "sessions" && (
          <SessionsView sessions={sessions} showToast={showToast} go={setRoute}
            openSession={openSession} />
        )}
        {route.name === "session" && (() => {
          const sess = sessions.find(s => s.session_id === route.sid);
          return sess
            ? <SessionDetailView key={sess.session_id} sess={sess} runs={runs} onInvoke={onInvoke}
                onClose={onCloseSession} showToast={showToast} goBack={() => setRoute({ name: "sessions" })} />
            : <SessionsView sessions={sessions} showToast={showToast} go={setRoute}
                openSession={openSession} />;
        })()}
        {route.name === "profiles" && <ProfilesView onCheck={(name) => showToast(`已发起连接检测：${name}`)} sessions={sessions} />}
        {route.name === "detail" && <DetailView pk={route.pk} goBack={() => setRoute({ name: "library" })} onExport={onExport} />}
      </main>
      {runActor && (
        <RunModal actor={runActor} onClose={() => setRunActor(null)} onRun={onRunSubmit} />
      )}
      {toast && (
        <div className="toast"><IconCheck size={14} />{toast}</div>
      )}
    </div>
  );
}

ReactDOM.createRoot(document.getElementById("root")).render(<App />);
