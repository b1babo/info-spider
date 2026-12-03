// 通用小组件：徽章 / 统计卡 / 空态 / 加载与错误态 / 参数 chip / 复制
import type { ReactNode } from "react";
import { useToast } from "./Toast";
import { IconAlert, IconInbox } from "./icons";

export function Badge({ tone, children, pulse, title }: {
  tone: "run" | "on" | "off" | "err" | "warn" | "ghost";
  children: ReactNode;
  pulse?: boolean;
  title?: string;
}) {
  return (
    <span className={`badge ${tone}${pulse ? " pulse" : ""}`} title={title}>{children}</span>
  );
}

export function ModeBadge({ mode }: { mode: string }) {
  return <Badge tone={mode === "api" ? "on" : "off"}>{mode === "api" ? "API" : "浏览器"}</Badge>;
}

export function StatCard({ label, value, hint, icon }: {
  label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode;
}) {
  return (
    <div className="stat-card">
      <div className="stat-top">
        <span className="stat-label">{label}</span>
        {icon && <span className="stat-ico">{icon}</span>}
      </div>
      <div className="stat-value num">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export function Empty({ children, icon }: { children: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty">
      <div className="e-ico">{icon ?? <IconInbox size={26} />}</div>
      {children}
    </div>
  );
}

export function Loading() {
  return (
    <div className="empty">
      <div className="spinner" />
      加载中…
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const conn = (error as { status?: number }).status === 0;
  return (
    <div className="empty">
      <div className="e-ico" style={{ color: "var(--red)" }}><IconAlert size={26} /></div>
      {conn ? "服务器未响应 · 确认后端已启动（默认 127.0.0.1:7666）" : error.message}
      {onRetry && (
        <div style={{ marginTop: 10 }}>
          <button className="btn" onClick={onRetry}>重试</button>
        </div>
      )}
    </div>
  );
}

export function ParamChips({ params }: { params: { name: string; required?: boolean }[] }) {
  if (!params?.length) return null;
  return (
    <div className="param-chips">
      {params.map(p => (
        <span className="param-chip" key={p.name} title={p.required ? "必填" : "可选"}
          style={p.required ? { color: "var(--accent)", background: "var(--accent-soft)", fontWeight: 600 } : undefined}>
          {p.name}{p.required ? " *" : ""}
        </span>
      ))}
    </div>
  );
}

export function copyText(text: string, showToast: (m: string) => void, doneMsg = "已复制") {
  navigator.clipboard?.writeText(text).then(
    () => showToast(doneMsg),
    () => showToast("复制失败"),
  );
}

/** 远程浏览器启动命令（在 browser_host 机器上执行；每个 profile 一个端口/实例目录） */
export function browserCommand(browserType: string, port: string | number, name: string) {
  return `${browserType === "chrome" ? "chrome.exe" : "msedge.exe"} --remote-debugging-port=${port || 9222} --user-data-dir=./profiles/${name || "<name>"}`;
}


export function CopyButton({ text, doneMsg }: { text: string; doneMsg?: string }) {
  const { showToast } = useToast();
  return (
    <button className="ins-copy" title="复制" onClick={() => copyText(text, showToast, doneMsg)}>
      <IconCopyBtn />
    </button>
  );
}

function IconCopyBtn() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <rect x="9" y="9" width="12" height="12" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  );
}

export function SessionId({ sid, size }: { sid: string; size?: number }) {
  return (
    <span style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
      <span className="ins-tid" style={size ? { fontSize: size } : undefined}>{sid}</span>
      <CopyButton text={sid} doneMsg="已复制 session_id" />
    </span>
  );
}

/** 通用确认弹层（删除等危险操作）：遮罩点击取消，danger 红色确认键 */
export function ConfirmDialog({ title, hint, children, confirmText = "确认", danger = false,
                                busy = false, onConfirm, onCancel }: {
  title: string; hint?: ReactNode; children?: ReactNode;
  confirmText?: string; danger?: boolean; busy?: boolean;
  onConfirm: () => void; onCancel: () => void;
}) {
  return (
    <div className="modal-scrim" onClick={busy ? undefined : onCancel}>
      <div className="modal-card confirm-card" onClick={e => e.stopPropagation()}>
        <div className="modal-head">
          <div>
            <div className="card-title">{title}</div>
            {hint && <div className="card-hint">{hint}</div>}
          </div>
        </div>
        {children && <div className="modal-body">{children}</div>}
        <div className="modal-foot">
          <button className="btn" onClick={onCancel} disabled={busy}>取消</button>
          <button className={"btn " + (danger ? "danger" : "primary")} onClick={onConfirm} disabled={busy}>
            {busy ? "处理中…" : confirmText}
          </button>
        </div>
      </div>
    </div>
  );
}
