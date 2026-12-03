// ============ 展示组件：统计卡 / 资源行 / 表格区段 ============
const { useState, useRef, useEffect } = React;

// ---------- 统计卡 ----------
function StatCard({ label, value, unit, delta, deltaNote, spark, sparkColor }) {
  return (
    <div className="card stat-card">
      <div className="stat-label">{label}</div>
      <div className="stat-value num">{value}{unit && <span className="unit">{unit}</span>}</div>
      <div className="stat-foot">
        {delta != null && (
          <span className={"delta " + (delta > 0 ? "up" : delta < 0 ? "down" : "flat")}>
            {delta !== 0 && <IconArrowUp size={12} style={delta < 0 ? { transform: "rotate(180deg)" } : null} />}
            {delta === 0 ? "持平" : fmtPct(delta)}
          </span>
        )}
        {deltaNote && <span className="delta-note">{deltaNote}</span>}
        {spark && <Sparkline data={spark} color={sparkColor || "var(--ink)"} />}
      </div>
    </div>
  );
}

// ---------- 资源列表行 ----------
function ResourceRow({ r, onOpen }) {
  const p = PLATFORM_MAP[r.platform];
  const a = r.analytics;
  const likeSeries = r.history.map(h => h.likes || 0);
  const hasLikes = likeSeries.some(v => v > 0);
  return (
    <button className="res-row" onClick={() => onOpen(r)}>
      <PlatformMark pid={r.platform} size={26} radius={7} />
      <div className="res-main">
        <div className="res-meta">
          <span className="author">{r.author.name}</span>
          {p.name !== r.author.name && <React.Fragment><span>·</span><span>{p.name}</span></React.Fragment>}
          <span>·</span>
          <span>{relTime(r.created)}</span>
        </div>
        <div className="res-content">{r.content}</div>
        {r.hashtags && r.hashtags.length > 0 && (
          <div className="res-tags">
            {r.hashtags.slice(0, 3).map(t => <span className="tag" key={t}>#{t}</span>)}
            {r.suggest && <span className="tag" style={{ color: "var(--text-2)", background: "var(--hover)" }}>+{r.suggest.newCount} 新关键词</span>}
            {r.trend && <span className="tag" style={{ color: "var(--text-2)", background: "var(--hover)" }}>热度 {r.trend.score}</span>}
            {r.rank && <span className="tag" style={{ color: "var(--text-2)", background: "var(--hover)" }}>排名 #{r.rank}</span>}
          </div>
        )}
      </div>
      <div className="res-side">
        <div className="res-stats num">
          {a.views > 0 && <span><IconEye size={13} /> {fmtNum(a.views)}</span>}
          {a.likes > 0 && <span><IconHeart size={13} /> {fmtNum(a.likes)}</span>}
          {a.replies > 0 && <span><IconReply size={13} /> {fmtNum(a.replies)}</span>}
          {r.suggest && <span>{fmtNum(r.suggest.count)} 词</span>}
          {r.trend && <span><IconTrend size={13} /> {r.trend.score}</span>}
          {a.likes === 0 && a.views === 0 && !r.suggest && !r.trend && <span>{fmtDate(r.created)}</span>}
        </div>
        {hasLikes
          ? <div title="点赞增长（多次抓取历史）"><Sparkline data={likeSeries} w={64} h={18} color={p.color} /></div>
          : <span className="res-time">入库 {relTime(r.firstSeen)}</span>}
      </div>
    </button>
  );
}

// ---------- action 执行历史表（action_runs 表） ----------
// compact：窄栏用 —— 隐藏冗余「会话」列（如会话详情页，标题已注明过滤条件）并收窄内边距
function ActionRunsTable({ runs, limit, compact }) {
  const rows0 = (limit ? runs.slice(0, limit) : runs);
  const rows = [...rows0].sort((a, b) => b.started.localeCompare(a.started));
  return (
    <div className="tbl-wrap">
      <table className={"tbl" + (compact ? " compact" : "")}>
        <thead>
          <tr>
            <th>能力</th><th>Action</th>{!compact && <th>会话</th>}<th>开始时间</th><th>耗时</th>
            <th style={{ textAlign: "right" }}>抓取</th><th style={{ textAlign: "right" }}>入库</th><th style={{ textAlign: "right" }}>去重</th><th>状态</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(run => (
            <tr key={run.id}>
              <td><span className="mono" style={{ fontSize: 11.5, fontWeight: 550 }}>{run.actor}</span></td>
              <td><span className="mono" style={{ fontSize: 11.5, color: "var(--text-2)" }}>{run.action}</span></td>
              {!compact && <td className="mono sub">{run.session || "—"}</td>}
              <td className="sub">{relTime(run.started)}</td>
              <td className="sub">{fmtDur(run.dur)}</td>
              <td className="num" style={{ textAlign: "right" }}>{run.total}</td>
              <td className="num" style={{ textAlign: "right", fontWeight: 600 }}>+{run.added}</td>
              <td className="num sub" style={{ textAlign: "right" }}>{run.skipped}</td>
              <td>
                {run.status === "success"
                  ? <span className="state" style={{ color: "var(--green)" }}><IconCheck size={13} /> 成功</span>
                  : <span className="badge err" title={run.error}>异常</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ---------- 高互动资源迷你榜 ----------
function TopResources({ resources, onOpen }) {
  const top = [...resources].filter(r => r.analytics.likes > 0).sort((a, b) => b.analytics.likes - a.analytics.likes).slice(0, 5);
  return (
    <div style={{ display: "flex", flexDirection: "column" }}>
      {top.map((r, i) => {
        const p = PLATFORM_MAP[r.platform];
        return (
          <button key={r.pk} className="res-row" style={{ padding: "10px 20px", gap: 10, alignItems: "center" }} onClick={() => onOpen(r)}>
            <span className="num" style={{ color: "var(--text-3)", fontSize: 12, width: 14, flex: "none" }}>{i + 1}</span>
            <div className="res-main" style={{ display: "flex", flexDirection: "column", gap: 2 }}>
              <div style={{ fontSize: 12.5, fontWeight: 530, display: "-webkit-box", WebkitLineClamp: 1, WebkitBoxOrient: "vertical", overflow: "hidden", lineHeight: 1.5 }}>
                {r.content.split("\n")[0]}
              </div>
              <div style={{ fontSize: 11, color: "var(--text-3)" }}>{r.author.name}{p.name !== r.author.name ? " · " + p.name : ""}</div>
            </div>
            <span className="num" style={{ display: "inline-flex", alignItems: "center", gap: 4, fontSize: 12, color: "var(--text-2)", flex: "none" }}>
              <IconHeart size={12} /> {fmtNum(r.analytics.likes)}
            </span>
          </button>
        );
      })}
    </div>
  );
}

// ---------- 复制到剪贴板 ----------
function copyText(text, showToast, msg) {
  try { if (navigator.clipboard) navigator.clipboard.writeText(text); } catch (e) {}
  showToast(msg);
}

// ---------- 会话列表（可点击行 → 进入会话详情） ----------
function SessionTable({ sessions, openSession, showToast }) {
  return (
    <table className="tbl">
      <thead>
        <tr>
          <th>会话 ID</th><th>能力</th><th>连接</th><th>目标</th>
          <th>最近执行</th><th style={{ textAlign: "right" }}>已执行</th><th>启动</th><th>状态</th>
        </tr>
      </thead>
      <tbody>
        {sessions.map(s => {
          const lastAct = s.actions_done[s.actions_done.length - 1];
          return (
            <tr key={s.session_id} className="rowlink" onClick={() => openSession(s.session_id)}>
              <td>
                <span className="ins-tid">{s.session_id}</span>
                <button className="ins-copy" title="复制 session_id"
                  onClick={e => { e.stopPropagation(); copyText(s.session_id, showToast, "已复制 session_id"); }}>
                  <IconCopy size={12} />
                </button>
              </td>
              <td><span className="mono" style={{ fontSize: 11.5, fontWeight: 550 }}>{s.actor}</span></td>
              <td>
                <span className="mono" style={{ fontSize: 11.5 }}>{s.profile}</span>
                <span className={"badge " + (s.mode === "api" ? "on" : "off")} style={{ marginLeft: 6 }}>{s.mode === "api" ? "API" : "浏览器"}</span>
              </td>
              <td>
                {s.url
                  ? <span className="mono sub" style={{ fontSize: 11, display: "block", maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>{s.url}</span>
                  : <span className="sub">—</span>}
              </td>
              <td><span className="mono" style={{ fontSize: 11.5, color: "var(--text-2)" }}>{lastAct}</span></td>
              <td className="num" style={{ textAlign: "right", fontWeight: 550 }}>{s.actions_done.length}</td>
              <td className="sub">{relTime(s.created)}</td>
              <td>
                <span className="badge run"><span className="dot pulse" style={{ background: "var(--accent)" }}></span>运行中</span>
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ---------- 会话详情（信息 + 调 action + 会话内运行历史） ----------
function SessionDetailView({ sess, runs, onInvoke, onClose, showToast, goBack }) {
  const actor = ACTOR_MAP[sess.actor];
  const actions = actor ? actor.actions : [];
  const [act, setAct] = useState(actions[0] ? actions[0].name : "");
  const [params, setParams] = useState("{}");
  const myRuns = [...runs.filter(r => r.session === sess.session_id)]
    .sort((a, b) => b.started.localeCompare(a.started));

  const curAction = actions.find(a => a.name === act);
  const invoke = () => {
    let p = {};
    try { p = params.trim() ? JSON.parse(params) : {}; }
    catch (e) { showToast("参数不是合法 JSON"); return; }
    onInvoke(sess.session_id, act, p);
  };

  return (
    <div className="view-wrap fade-in" data-screen-label="会话详情">
      <div className="topbar">
        <div className="topbar-actions" style={{ alignItems: "center" }}>
          <button className="btn ghost" onClick={goBack}><IconBack size={14} />返回列表</button>
          <div style={{ width: 1, height: 18, background: "var(--border)" }}></div>
          <span className="ins-tid" style={{ fontSize: 15 }}>{sess.session_id}</span>
          <button className="ins-copy" title="复制 session_id" onClick={() => copyText(sess.session_id, showToast, "已复制 session_id")}><IconCopy size={13} /></button>
          <span className="badge run"><span className="dot pulse" style={{ background: "var(--accent)" }}></span>运行中</span>
          <span className={"badge " + (sess.mode === "api" ? "on" : "off")}>{sess.mode === "api" ? "API" : "浏览器"}</span>
        </div>
        <div className="topbar-actions">
          <button className="btn" onClick={() => onClose(sess.session_id)}>
            <IconCheck size={13} />关闭会话
          </button>
        </div>
      </div>

      <div className="detail-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: 14, minWidth: 0 }}>
          <div className="card">
            <div className="card-head">
              <div>
                <div className="card-title">调用 action</div>
                <div className="card-hint">POST /api/sessions/{sess.session_id}/actions/{"{name}"} · 即存即落库</div>
              </div>
            </div>
            <div style={{ padding: "12px 20px 16px" }}>
              <div className="ins-invoke">
                <select className="select" style={{ flex: "none", maxWidth: 190 }} value={act} onChange={e => setAct(e.target.value)}>
                  {actions.map(a => <option key={a.name} value={a.name}>{a.name}</option>)}
                </select>
                <input className="input mono" style={{ height: 30, fontSize: 11.5 }} placeholder='{"max": 100}'
                  value={params} onChange={e => setParams(e.target.value)}
                  onKeyDown={e => { if (e.key === "Enter") invoke(); }} />
                <button className="btn primary" style={{ height: 30, flex: "none" }} onClick={invoke}>执行</button>
              </div>
              {curAction && curAction.params.length > 0 && (
                <div className="param-chips" style={{ justifyContent: "flex-start", marginTop: 8, maxWidth: "none" }}>
                  {curAction.params.map(pp => (
                    <span className="param-chip" key={pp.p} title={pp.req ? "必填" : "可选"}
                      style={pp.req ? { color: "var(--accent)", background: "var(--accent-soft)", fontWeight: 600 } : null}>
                      {pp.p}{pp.req ? " *" : ""}
                    </span>
                  ))}
                </div>
              )}
              <div className="card-hint" style={{ marginTop: 8 }}>
                <button className="btn ghost" style={{ height: 22, fontSize: 11, padding: "0 8px" }}
                  onClick={() => copyText(
                    `curl -X POST http://127.0.0.1:7666/api/sessions/${sess.session_id}/actions/${act} -H "Content-Type: application/json" -d '{"params": ${params.trim() || "{}"}}'`,
                    showToast, "已复制 API 调用命令")}>
                  <IconCopy size={12} />复制这条调用的 curl
                </button>
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-head">
              <div>
                <div className="card-title">该会话的运行历史</div>
                <div className="card-hint">action_runs 表中 session = {sess.session_id} 的记录</div>
              </div>
            </div>
            <div style={{ marginTop: 8 }}>
              {myRuns.length > 0
                ? <ActionRunsTable runs={myRuns} compact />
                : <div className="empty">还没有执行记录 · 上面选一个 action 点「执行」</div>}
            </div>
          </div>
        </div>

        <div className="rail">
          <div className="card rail-card">
            <div className="card-title">会话信息</div>
            <div className="meta-list" style={{ marginTop: 12 }}>
              <div className="meta-row"><span className="meta-k">能力</span><span className="meta-v mono">{sess.actor}</span></div>
              <div className="meta-row"><span className="meta-k">连接</span><span className="meta-v mono">{sess.profile}</span></div>
              <div className="meta-row"><span className="meta-k">模式</span><span className="meta-v">{sess.mode === "api" ? "API" : "浏览器"}</span></div>
              <div className="meta-row"><span className="meta-k">目标 URL</span><span className="meta-v mono" title={sess.url || ""}>{sess.url || "—"}</span></div>
              <div className="meta-row"><span className="meta-k">启动时间</span><span className="meta-v">{fmtDate(sess.created)} {relTime(sess.created)}</span></div>
              <div className="meta-row"><span className="meta-k">状态</span><span className="meta-v">运行中</span></div>
            </div>
          </div>
          <div className="card rail-card">
            <div className="card-title">已执行 · {sess.actions_done.length}</div>
            <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 10 }}>
              {sess.actions_done.map((a, i) => (
                <span className="param-chip" key={a + i} style={i === 0 ? { opacity: .6 } : null}>{a}</span>
              ))}
            </div>
          </div>
          {actor && (
            <div className="card rail-card">
              <div className="card-title">可用 action · {actions.length}</div>
              <div style={{ display: "flex", flexDirection: "column", gap: 7, marginTop: 10 }}>
                {actions.map(a => (
                  <div key={a.name} style={{ fontSize: 11.5, lineHeight: 1.5 }}>
                    <button className="mono" style={{ fontSize: 11.5, fontWeight: 600, color: a.name === act ? "var(--accent)" : "var(--text)", padding: 0 }}
                      onClick={() => setAct(a.name)}>{a.name}</button>
                    <div style={{ color: "var(--text-3)", fontSize: 11 }}>{a.desc}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

// ---------- 运行弹层（能力页 → 运行：选连接 + 目标 URL → run 实例化会话） ----------
function RunModal({ actor, onClose, onRun }) {
  const [profile, setProfile] = useState(null);
  const [url, setUrl] = useState("");
  const isApi = actor.mode === "api";
  const compatible = PROFILES.filter(p => p.mode === actor.mode);
  const canRun = profile && (isApi || url.trim());
  return (
    <div className="modal-scrim" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal-card fade-in">
        <div className="modal-head">
          <div>
            <div className="card-title" style={{ fontSize: 15 }}>运行 <span className="mono" style={{ fontSize: 14 }}>{actor.name}</span></div>
            <div className="card-hint" style={{ marginTop: 2 }}>
              选连接（+ 目标 URL）→ POST /api/actors/{"{actor}"}/run 实例化为会话，拿 session_id 调 action
            </div>
          </div>
          <button className="btn ghost" style={{ height: 26, marginLeft: "auto", flex: "none" }} onClick={onClose}>✕</button>
        </div>
        <div className="modal-body">
          <div className="pick-label">能力 · 已选定</div>
          <div className="pick-item on" style={{ cursor: "default" }}>
            <span className="pick-name">{actor.name}</span>
            <span className="pick-desc">{actor.desc} · {actor.actions.length} 个业务 action · {isApi ? "API 模式" : "浏览器模式"}</span>
          </div>
          <div className="pick-label">连接 · Profile<span style={{ fontWeight: 450, color: "var(--text-3)" }}> · 需 {isApi ? "API" : "浏览器"}模式（不匹配已禁用）</span></div>
          <div className="pick-list">
            {PROFILES.map(p => {
              const ok = p.mode === actor.mode;
              return (
                <button key={p.name} className={"pick-item" + (profile === p ? " on" : "")}
                  disabled={!ok} title={ok ? "" : "与所选能力的模式不匹配"}
                  onClick={() => setProfile(p)}>
                  <span className="pick-name">{p.name}</span>
                  <span className="pick-desc">{p.mode === "api" ? "API" : "浏览器"} · {p.health === "online" ? "在线" : p.health === "offline" ? "离线" : "未检测"}</span>
                </button>
              );
            })}
          </div>
          <div>
            <div className="pick-label" style={{ marginBottom: 6 }}>
              目标 URL{isApi ? "（API 模式可留空，参数在 action 里传）" : " · init 时导航"}
            </div>
            <input className="input" placeholder={isApi ? "可留空" : "https://x.com/…"} value={url} onChange={e => setUrl(e.target.value)} />
          </div>
          {compatible.length === 1 && !profile && (
            <div className="card-hint">该模式下只有 <span className="mono">{compatible[0].name}</span> 一个连接，选中后即可运行</div>
          )}
        </div>
        <div className="modal-foot">
          <button className="btn ghost" onClick={onClose}>取消</button>
          <button className="btn primary" disabled={!canRun} onClick={() => onRun({ actor, profile, url: url.trim() })}>
            运行（获得 session_id）
          </button>
        </div>
      </div>
    </div>
  );
}

// ---------- 能力视图（Actors · 主入口：详情 → 运行） ----------
// 平台分组：actor 名前缀 → 分组（B1 叠加方案 1：独立滚动 + 过滤 + 分组折叠）
const PLATFORMS = [
  { key: "twitter", label: "Twitter/X" },
  { key: "reddit", label: "Reddit" },
  { key: "google", label: "Google" },
  { key: "bing", label: "Bing" },
  { key: "product_hunt", label: "Product Hunt" },
];
const platOf = name => (PLATFORMS.find(p => name.startsWith(p.key)) || { key: "other" }).key;

function ActorsView({ onRun }) {
  const [sel, setSel] = useState(ACTORS[0].name);
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(() => ({ [platOf(ACTORS[0].name)]: true }));
  const listRef = useRef(null);
  const actor = ACTORS.find(a => a.name === sel);
  const actionCount = ACTORS.reduce((s, a) => s + a.actions.length, 0);
  const kw = q.trim().toLowerCase();
  const filtered = kw
    ? ACTORS.filter(a => (a.name + " " + a.desc).toLowerCase().includes(kw))
    : ACTORS;

  const toggle = p => setOpen(o => ({ ...o, [p]: !o[p] }));
  const pickActor = a => {
    setSel(a.name);
    setOpen(o => ({ ...o, [platOf(a.name)]: true }));
  };

  // 选中项始终滚进可视区（点选 / 过滤后重选）
  useEffect(() => {
    const el = listRef.current && listRef.current.querySelector(".actor-item.active");
    if (el) el.scrollIntoView({ block: "nearest" });
  }, [sel, kw]);

  const renderItem = a => (
    <button key={a.name} className={"actor-item" + (a.name === sel ? " active" : "")} onClick={() => pickActor(a)}>
      <span className="a-name">{a.name}</span>
      <span className="a-desc">{a.desc}</span>
    </button>
  );

  return (
    <div className="view-wrap fade-in" data-screen-label="能力">
      <div className="topbar">
        <div>
          <div className="topbar-title">能力</div>
          <div className="topbar-sub">{ACTORS.length} 个 Actor · 共 {actionCount} 个业务 Action · src/actors/ 自动发现 · init/cleanup 生命周期由 run / close 端点托管</div>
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
                  const items = ACTORS.filter(a => platOf(a.name) === p.key);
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
          <div className="actor-foot">{filtered.length}/{ACTORS.length} 个能力 · 共 {filtered.reduce((s, a) => s + a.actions.length, 0)} 个 action</div>
        </div>
        <div className="card">
          <div className="card-head" style={{ paddingBottom: 14, borderBottom: "1px solid var(--border)", marginTop: 0, flex: "none" }}>
            <div>
              <div className="card-title mono" style={{ fontSize: 14 }}>{actor.name}</div>
              <div className="card-hint" style={{ marginTop: 2 }}>{actor.desc}</div>
            </div>
            <div style={{ display: "flex", gap: 6 }}>
              <span className="badge off mono">class: {actor.cls}</span>
              <span className={"badge " + (actor.mode === "api" ? "on" : "off")}>{actor.mode === "api" ? "API 模式" : "浏览器模式"}</span>
              <button className="btn primary" style={{ height: 26, fontSize: 12 }} onClick={() => onRun(actor)}>
                <IconBlocks size={13} />运行
              </button>
            </div>
          </div>
          <div className="detail-scroll" style={{ padding: "4px 20px 14px" }}>
            <div className="action-list">
              {actor.actions.map(ac => (
                <div className="action-row" key={ac.name}>
                  <span className="action-name">{ac.name}</span>
                  <span className="action-desc">{ac.desc}</span>
                  <span className="param-chips">
                    {ac.params.length > 0
                      ? ac.params.map(pp => (
                          <span className="param-chip" key={pp.p} title={pp.req ? "必填" : "可选"}
                            style={pp.req ? { color: "var(--accent)", background: "var(--accent-soft)", fontWeight: 600 } : null}>
                            {pp.p}{pp.req ? " *" : ""}
                          </span>
                        ))
                      : <span className="param-chip" style={{ opacity: .6 }}>无参数</span>}
                  </span>
                </div>
              ))}
            </div>
            <div className="card-hint" style={{ marginTop: 10, lineHeight: 1.7 }}>
              运行后通过 <span className="mono">POST /api/sessions/{"{session_id}"}/actions/{"{name}"}</span> 调用上述 action；
              带 <span style={{ color: "var(--accent)", fontWeight: 600 }}>*</span> 为必填参数
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- 连接视图（Profiles） ----------
function ProfilesView({ onCheck, sessions }) {
  const busyBy = {};
  sessions.forEach(s => { busyBy[s.profile] = s.session_id; });
  const healthMap = {
    online: { label: "在线", cls: "", dotCls: "on" },
    offline: { label: "离线", cls: "err", dotCls: "" },
    unchecked: { label: "未检测", cls: "off", dotCls: "off" },
  };
  return (
    <div className="view-wrap fade-in" data-screen-label="连接">
      <div className="topbar">
        <div>
          <div className="topbar-title">连接</div>
          <div className="topbar-sub">{PROFILES.length} 个 Profile · 来自 config.yaml · 浏览器走 CDP 远程调试端口，API 走密钥/代理 · 同一连接同时只服务一个会话</div>
        </div>
      </div>
      <div className="profile-grid">
        {PROFILES.map(pf => {
          const h = healthMap[pf.health];
          const holder = busyBy[pf.name];
          const compat = ACTORS.filter(a => a.mode === pf.mode);
          return (
            <div className="card profile-card" key={pf.name}>
              <div className="health-line">
                <div style={{ display: "flex", alignItems: "center", gap: 9 }}>
                  <span className="mono" style={{ fontSize: 13.5, fontWeight: 650 }}>{pf.name}</span>
                  <span className={"badge " + (pf.mode === "api" ? "on" : "off")}>{pf.mode === "api" ? "API" : "浏览器"}</span>
                  {holder && <span className="badge run" title={holder}>占用中 · {holder}</span>}
                </div>
                <span className={"state " + h.cls}>
                  <span className={"dot " + h.dotCls + (pf.health === "online" ? " pulse" : "")}></span>{h.label}
                </span>
              </div>
              <div className="conn-line">{pf.target}</div>
              <div className="health-line" style={{ fontSize: 11.5, color: "var(--text-3)" }}>
                <span>{holder ? "会话关闭后自动释放" : pf.note}</span>
                <button className="btn ghost" style={{ height: 24, fontSize: 11.5, flex: "none" }}
                  onClick={() => onCheck(pf.name)}>检测连接</button>
              </div>
              <div>
                <div className="sec-label" style={{ marginBottom: 6 }}>可运行的能力 · {compat.length}</div>
                <div className="bound-tasks">
                  {compat.map(a => <span className="bound-chip" key={a.name}>{a.name}</span>)}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

Object.assign(window, { StatCard, ResourceRow, ActionRunsTable, TopResources, Menu, SessionTable, SessionDetailView, RunModal, ActorsView, ProfilesView });
function Menu({ open, items, onClose }) {
  if (!open) return null;
  return (
    <React.Fragment>
      <div className="scrim" onClick={onClose}></div>
      <div className="menu fade-in">
        {items.map((it, i) => it.sep
          ? <div className="menu-sep" key={i}></div>
          : (
            <button className="menu-item" key={i} onClick={() => { onClose(); it.onClick && it.onClick(); }}>
              {it.icon}{it.label}{it.hint && <span className="m-hint">{it.hint}</span>}
            </button>
          ))}
      </div>
    </React.Fragment>
  );
}
