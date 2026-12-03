// 资源导出菜单（设计稿 ExportButton 同形态）：拉当前筛选的全量结果 → JSON / CSV blob 下载
// 列表接口单页上限 200，循环分页拉满；数据在浏览器侧组装，不动后端
import { useState } from "react";
import { api } from "../api/client";
import { IconDownload, IconCopy } from "./icons";
import { useToast } from "./Toast";
import type { ResourceSummary } from "../api/types";

export type ExportFilters = {
  platform?: string;
  resource_type?: string;
  q?: string;
  sort?: string;
  first_seen_after?: string;
  first_seen_before?: string;
  has_outputs?: boolean;
  has_comments?: boolean;
};

const CSV_COLS = [
  "pk", "platform", "resource_type", "id", "created", "first_seen_at", "last_seen_at",
  "capture_count", "likes", "views", "replies", "author", "url", "description", "content",
] as const;

/** CSV 单元格转义：含逗号/引号/换行时引号包裹，内部引号翻倍 */
function csvCell(v: unknown): string {
  const s = v == null ? "" : String(v);
  return /[",\n\r]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
}

function download(content: string, filename: string, mime: string) {
  const url = URL.createObjectURL(new Blob([content], { type: mime }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}

export function ExportMenu({ filters, count }: { filters: ExportFilters; count: number }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const { showToast } = useToast();

  const collectAll = async (): Promise<ResourceSummary[]> => {
    const out: ResourceSummary[] = [];
    let offset = 0;
    for (;;) {
      const page = await api.resources({ ...filters, limit: 200, offset });
      out.push(...page.items);
      offset += 200;
      if (out.length >= page.total || page.items.length === 0) break;
    }
    return out;
  };

  const exportAs = async (fmt: "JSON" | "CSV") => {
    setOpen(false);
    setBusy(true);
    try {
      const items = await collectAll();
      const stamp = new Date().toISOString().slice(0, 16).replace(/[-:T]/g, "");
      if (fmt === "JSON") {
        download(JSON.stringify(items, null, 2), `resources-${stamp}.json`, "application/json");
      } else {
        const lines = [CSV_COLS.join(",")];
        for (const r of items) {
          const row = {
            pk: r.pk, platform: r.platform, resource_type: r.resource_type, id: r.id,
            created: r.created, first_seen_at: r.first_seen_at, last_seen_at: r.last_seen_at,
            capture_count: r.capture_count, likes: r.analytics?.likes, views: r.analytics?.views,
            replies: r.analytics?.replies, author: r.author?.display_name || r.author?.name,
            url: r.url, description: r.description, content: r.content,
          };
          lines.push(CSV_COLS.map(c => csvCell(row[c])).join(","));
        }
        download("\ufeff" + lines.join("\n"), `resources-${stamp}.csv`, "text/csv"); // BOM：Excel 中文不乱码
      }
      showToast(`已导出 ${items.length} 条 · ${fmt}`);
    } catch (e) {
      showToast(`导出失败：${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="menu-anchor">
      <button className="btn" disabled={busy} onClick={() => setOpen(o => !o)}>
        <IconDownload size={14} />{busy ? "导出中…" : "导出"}
      </button>
      {open && (
        <>
          <div className="scrim" onClick={() => setOpen(false)}></div>
          <div className="menu fade-in">
            <button className="menu-item" onClick={() => exportAs("JSON")}>
              <IconCopy size={13} />下载 JSON<span className="m-hint">{count} 条</span>
            </button>
            <button className="menu-item" onClick={() => exportAs("CSV")}>
              <IconCopy size={13} />下载 CSV<span className="m-hint">{count} 条</span>
            </button>
          </div>
        </>
      )}
    </div>
  );
}
