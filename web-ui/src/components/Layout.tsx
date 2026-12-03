// 布局：侧栏（导航 + 实时计数 + 服务器状态） + 内容区
import { NavLink, Outlet } from "react-router-dom";
import { api } from "../api/client";
import { usePoll, useApi } from "../hooks/useApi";
import { IconHome, IconDatabase, IconBlocks, IconTasks, IconPlug, IconDatabase as IconDb, IconTrend } from "./icons";

export function Layout() {
  const sessions = usePoll(() => api.sessions(), [], 4000);
  const actors = useApi(() => api.actors(), []);
  const profiles = useApi(() => api.profiles(), []);
  const health = usePoll(() => api.health(), [], 10000);
  const online = health.data?.status === "ok";

  const groups = [
    {
      label: "数据", items: [
        { to: "/", icon: <IconHome size={15} />, label: "总览", count: undefined as number | undefined, end: true },
        { to: "/resources", icon: <IconDatabase size={15} />, label: "资源库", count: undefined, end: false },
        { to: "/stats", icon: <IconTrend size={15} />, label: "统计", count: undefined, end: false },
      ],
    },
    {
      label: "采集", items: [
        { to: "/actors", icon: <IconBlocks size={15} />, label: "能力", count: actors.data?.actors.length, end: false },
        { to: "/sessions", icon: <IconTasks size={15} />, label: "会话", count: sessions.data?.sessions.length, end: false },
      ],
    },
    {
      label: "系统", items: [
        { to: "/profiles", icon: <IconPlug size={15} />, label: "连接", count: profiles.data?.profiles.length, end: false },
      ],
    },
  ];

  return (
    <div className="app">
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
              <NavLink key={it.to} to={it.to} end={it.end}
                className={({ isActive }) => "nav-item" + (isActive ? " active" : "")}>
                {it.icon}{it.label}
                {it.count != null && <span className="count num">{it.count}</span>}
              </NavLink>
            ))}
          </nav>
        ))}
        <div className="sidebar-foot">
          <div className="foot-line">
            <span className="dot" style={{ background: online ? "var(--green)" : "var(--red)" }}></span>
            服务器 · <span className="mono">127.0.0.1:7666</span>
          </div>
          <div className="foot-line"><IconDb size={12} />SQLite · <span className="mono">spider.db</span></div>
        </div>
      </aside>
      <main className="main">
        <Outlet />
      </main>
    </div>
  );
}
