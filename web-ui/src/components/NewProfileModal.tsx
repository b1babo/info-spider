// 新增 profile 弹层：表单 → POST /api/profiles（写回 config.yaml 并热加载）；
// 浏览器模式实时生成远程浏览器启动命令（在 browser_host 机器上执行）
import { useMemo, useState } from "react";
import { api, ApiError } from "../api/client";
import type { ProfileInfo } from "../api/types";
import { useToast } from "./Toast";
import { copyText, browserCommand } from "./ui";

export function NewProfileModal({ profiles, onClose, onCreated }: {
  profiles: ProfileInfo[];
  onClose: () => void;
  onCreated: (name: string) => void;
}) {
  const { showToast } = useToast();
  const [name, setName] = useState("");
  const [mode, setMode] = useState<"browser" | "api">("browser");
  // host 预填现有 browser profile 的主机（同一台远程机器的惯例）
  const existingHost = profiles.find(p => p.mode === "browser")?.target.match(/@ (.+):\d+/)?.[1] ?? "";
  const [host, setHost] = useState(existingHost);
  const [port, setPort] = useState(() => {
    // 只取 browser profile 的 CDP 端口（target 形如 "msedge @ host:9222 (CDP)"）
    const used = profiles.filter(p => p.mode === "browser")
      .map(p => Number(p.target.match(/:(\d+) \(CDP\)/)?.[1] ?? 0));
    return String(Math.max(9222, ...used) + 1);
  });
  const [browserType, setBrowserType] = useState("msedge");
  const [maxSessions, setMaxSessions] = useState("");
  const [proxy, setProxy] = useState("");
  const [paramsText, setParamsText] = useState("");
  const [busy, setBusy] = useState(false);

  const validName = /^[a-zA-Z0-9_-]+$/.test(name);
  const portNum = Number(port);
  const validPort = Number.isInteger(portNum) && portNum >= 1 && portNum <= 65535;

  // API 模式 params 必须是合法 JSON 对象
  const paramsParsed = useMemo(() => {
    if (!paramsText.trim()) return { ok: true, value: {} };
    try {
      const v = JSON.parse(paramsText);
      return v && typeof v === "object" && !Array.isArray(v) ? { ok: true, value: v } : { ok: false as const };
    } catch { return { ok: false as const }; }
  }, [paramsText]);

  const browserFieldsOk = mode === "api" || (host.trim() !== "" && validPort);
  const canCreate = validName && browserFieldsOk && paramsParsed.ok && !busy;

  // 远程浏览器启动命令（在 browser_host 机器上执行）
  const command = mode === "browser" ? browserCommand(browserType, port, name) : "";

  const create = async () => {
    if (!canCreate) return;
    setBusy(true);
    try {
      await api.createProfile({
        name: name.trim(), mode,
        browser_host: mode === "browser" ? host.trim() : undefined,
        port: mode === "browser" ? portNum : undefined,
        browser_type: mode === "browser" ? browserType : undefined,
        max_sessions: maxSessions.trim() ? Number(maxSessions) : undefined,
        proxy: mode === "api" && proxy.trim() ? proxy.trim() : undefined,
        params: mode === "api" ? paramsParsed.value : undefined,
      });
      showToast(`已新增 profile ${name.trim()}（写入 config.yaml 并热加载）`);
      onCreated(name.trim());
    } catch (e) {
      showToast(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
  };

  return (
    <div className="modal-scrim" onClick={onClose}>
      <div className="modal-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="card-title">新增 profile</div>
            <div className="card-hint">写入 config.yaml 并热加载（无需重启）· 浏览器模式给出启动命令</div>
          </div>
          <button className="btn ghost" onClick={onClose}>取消</button>
        </div>
        <div className="modal-body">
          <div>
            <div className="pick-label" style={{ marginBottom: 8 }}>名称</div>
            <input className="input mono" placeholder="如 twitter_2"
              value={name} onChange={e => setName(e.target.value)} />
            {!validName && name !== "" && (
              <div className="card-hint" style={{ color: "var(--red)", marginTop: 6 }}>只允许字母、数字、下划线、连字符</div>
            )}
          </div>
          <div>
            <div className="pick-label" style={{ marginBottom: 8 }}>模式</div>
            <div style={{ display: "flex", gap: 8 }}>
              <button className={"pick-item" + (mode === "browser" ? " on" : "")} style={{ flex: 1 }}
                onClick={() => setMode("browser")}>
                <span className="pick-name">浏览器</span>
                <span className="pick-desc">连接远程浏览器（CDP）</span>
              </button>
              <button className={"pick-item" + (mode === "api" ? " on" : "")} style={{ flex: 1 }}
                onClick={() => setMode("api")}>
                <span className="pick-name">API</span>
                <span className="pick-desc">纯 HTTP（密钥/代理）</span>
              </button>
            </div>
          </div>

          {mode === "browser" ? (
            <>
              <div style={{ display: "flex", gap: 10 }}>
                <div style={{ flex: 1.5 }}>
                  <div className="pick-label" style={{ marginBottom: 8 }}>浏览器主机</div>
                  <input className="input mono" placeholder="192.168.2.119 或 localhost"
                    value={host} onChange={e => setHost(e.target.value)} />
                </div>
                <div style={{ flex: 1 }}>
                  <div className="pick-label" style={{ marginBottom: 8 }}>调试端口</div>
                  <input className="input mono" type="number" placeholder="9224"
                    value={port} onChange={e => setPort(e.target.value)} />
                </div>
                <div style={{ flex: 1 }}>
                  <div className="pick-label" style={{ marginBottom: 8 }}>浏览器</div>
                  <select className="select" style={{ width: "100%" }}
                    value={browserType} onChange={e => setBrowserType(e.target.value)}>
                    <option value="msedge">msedge</option>
                    <option value="chrome">chrome</option>
                  </select>
                </div>
              </div>
              <div>
                <div className="pick-label" style={{ marginBottom: 8 }}>并发上限（可选，默认 3）</div>
                <input className="input mono" type="number" placeholder="默认 3 · 设 1 互斥"
                  value={maxSessions} onChange={e => setMaxSessions(e.target.value)} />
              </div>
              <div>
                <div className="pick-label" style={{ marginBottom: 8 }}>启动浏览器</div>
                <div className="cmd-box">
                  <code className="mono">{command}</code>
                  <button className="btn sm ghost" onClick={() => copyText(command, showToast, "已复制启动命令")}>复制</button>
                </div>
                <div className="card-hint" style={{ marginTop: 6 }}>
                  在 {host.trim() || "远程浏览器所在"} 机器上执行（每个 profile 一个端口/实例目录）；启动后回来点「探测」确认在线
                </div>
              </div>
            </>
          ) : (
            <>
              <div>
                <div className="pick-label" style={{ marginBottom: 8 }}>代理（可选）</div>
                <input className="input mono" placeholder="http://127.0.0.1:20171"
                  value={proxy} onChange={e => setProxy(e.target.value)} />
              </div>
              <div>
                <div className="pick-label" style={{ marginBottom: 8 }}>API 参数（JSON，可选）</div>
                <textarea className="input mono" rows={3} placeholder={'{"api_key": "..."}'}
                  value={paramsText} onChange={e => setParamsText(e.target.value)} />
                {!paramsParsed.ok && (
                  <div className="card-hint" style={{ color: "var(--red)", marginTop: 6 }}>必须是合法的 JSON 对象</div>
                )}
              </div>
            </>
          )}
        </div>
        <div className="modal-foot">
          <span className="card-hint">配置即存即生效（热加载），服务器重启后从 config.yaml 读回</span>
          <button className="btn primary" disabled={!canCreate} onClick={create}>
            {busy ? "创建中…" : "创建 profile"}
          </button>
        </div>
      </div>
    </div>
  );
}
