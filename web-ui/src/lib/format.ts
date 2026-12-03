// 时间 / 数字格式化（与原型 data.jsx 保持一致的展示风格）
// 注意：后端时间戳有两种形态 —— SQLite "YYYY-MM-DD HH:MM:SS"（UTC，无时区标记）
// 与 ISO "2026-11-30T23:51:44Z"，还有 epoch 秒（session.created_at）。

/** SQLite naive datetime 视为 UTC；ISO 原样解析 */
export function parseTime(s: string | null | undefined): Date | null {
  if (!s) return null;
  // "2026-11-30 23:51:44" → "2026-11-30T23:51:44Z"
  const iso = /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(s) ? s.replace(" ", "T") + "Z" : s;
  const d = new Date(iso);
  return isNaN(d.getTime()) ? null : d;
}

export function fmtNum(n: number | null | undefined): string {
  if (n == null) return "—";
  if (n >= 10000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  if (n >= 1000) return n.toLocaleString("en-US");
  return String(n);
}

export function relTime(s: string | number | null | undefined): string {
  const d = typeof s === "number" ? new Date(s * 1000) : parseTime(s);
  if (!d) return "—";
  const diff = Date.now() - d.getTime();
  const m = Math.floor(diff / 60000);
  if (m < 1) return "刚刚";
  if (m < 60) return `${m} 分钟前`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} 小时前`;
  const day = Math.floor(h / 24);
  if (day < 7) return `${day} 天前`;
  return `${d.getUTCMonth() + 1} 月 ${d.getUTCDate()} 日`;
}

export function fmtDate(s: string | number | null | undefined): string {
  const d = typeof s === "number" ? new Date(s * 1000) : parseTime(s);
  if (!d) return "—";
  const sameYear = d.getUTCFullYear() === new Date().getUTCFullYear();
  const md = `${d.getUTCMonth() + 1} 月 ${d.getUTCDate()} 日`;
  return sameYear ? md : `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, "0")}-${String(d.getUTCDate()).padStart(2, "0")}`;
}

export function fmtTime(s: string | number | null | undefined): string {
  const d = typeof s === "number" ? new Date(s * 1000) : parseTime(s);
  if (!d) return "—";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getUTCHours())}:${p(d.getUTCMinutes())}:${p(d.getUTCSeconds())}`;
}

/** 快照时间短格式："12-03 14:22"（UTC；右栏增长历史表的紧凑时间列） */
export function fmtStamp(s: string | null | undefined): string {
  const d = parseTime(s);
  if (!d) return "—";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())} ${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
}

/** 秒 → "38 秒" / "1 分 28 秒" */
export function fmtDur(sec: number): string {
  if (sec < 60) return `${sec} 秒`;
  return `${Math.floor(sec / 60)} 分 ${sec % 60} 秒`;
}

/** 毫秒 → 与 fmtDur 同风格 */
export function fmtMs(ms: number): string {
  if (ms == null) return "—";
  if (ms < 1000) return `${ms} ms`;
  return fmtDur(Math.round(ms / 1000));
}

export function fmtUptime(sec: number): string {
  if (sec < 60) return `${Math.floor(sec)} 秒`;
  if (sec < 3600) return `${Math.floor(sec / 60)} 分钟`;
  return `${Math.floor(sec / 3600)} 小时 ${Math.floor((sec % 3600) / 60)} 分`;
}
