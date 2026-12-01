// action 执行历史表（对应 action_runs 表）；compact 用于窄栏（隐藏冗余列）
import type { ActionRun } from "../api/types";
import { fmtMs, relTime } from "../lib/format";
import { IconCheck } from "./icons";

export function RunsTable({ runs, limit, compact }: {
  runs: ActionRun[]; limit?: number; compact?: boolean;
}) {
  const rows = limit ? runs.slice(0, limit) : runs;
  return (
    <div className="tbl-wrap">
      <table className={"tbl" + (compact ? " compact" : "")}>
        <thead>
          <tr>
            <th>能力</th><th>Action</th>{!compact && <th>会话</th>}<th>开始时间</th><th>耗时</th>
            <th style={{ textAlign: "right" }}>抓取</th>
            <th style={{ textAlign: "right" }}>入库</th>
            <th style={{ textAlign: "right" }}>去重</th>
            <th>状态</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(run => (
            <tr key={run.id}>
              <td><span className="mono" style={{ fontSize: 11.5, fontWeight: 550 }}>{run.actor}</span></td>
              <td><span className="mono" style={{ fontSize: 11.5, color: "var(--text-2)" }}>{run.action}</span></td>
              {!compact && <td className="mono sub">{run.session_id}</td>}
              <td className="sub">{relTime(run.started_at)}</td>
              <td className="sub">{fmtMs(run.duration_ms)}</td>
              <td className="num" style={{ textAlign: "right" }}>{run.total}</td>
              <td className="num" style={{ textAlign: "right", fontWeight: 600 }}>+{run.added}</td>
              <td className="num sub" style={{ textAlign: "right" }}>{run.skipped}</td>
              <td>
                {run.status === "success"
                  ? <span className="state" style={{ color: "var(--green)" }}><IconCheck size={13} /> 成功</span>
                  : <span className="badge err" title={run.error ?? undefined}>异常</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
