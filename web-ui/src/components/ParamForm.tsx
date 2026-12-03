// Schema 驱动的参数表单：run 初始化参数与 action 参数共用。
// 类型 → 输入框映射（string→text / integer,number→number / boolean→三态选择），必填红星，default 预填。
import type { ActionParam } from "../api/types";

export type FormValue = string | boolean | undefined;
export type FormState = Record<string, FormValue>;

/** 各参数的 default → 表单初值 */
export function paramDefaults(specs: ActionParam[]): FormState {
  const o: FormState = {};
  for (const p of specs) {
    if (p.default !== undefined) {
      o[p.name] = typeof p.default === "boolean" ? p.default : String(p.default);
    }
  }
  return o;
}

/** 表单值 → 请求 params：数字转 Number，空/未设置不传 */
export function buildParams(specs: ActionParam[], form: FormState): Record<string, unknown> {
  const o: Record<string, unknown> = {};
  for (const p of specs) {
    const v = form[p.name];
    if (v === undefined || v === "") continue;
    if (p.type === "integer" || p.type === "number") {
      const n = Number(v);
      if (!Number.isNaN(n)) o[p.name] = n;
    } else {
      o[p.name] = v;
    }
  }
  return o;
}

export function missingRequired(specs: ActionParam[], form: FormState): ActionParam[] {
  return specs.filter(p => p.required && (form[p.name] === undefined || form[p.name] === ""));
}

export function ParamForm({ specs, form, onChange }: {
  specs: ActionParam[];
  form: FormState;
  onChange: (update: (f: FormState) => FormState) => void;
}) {
  if (specs.length === 0) return null;
  return (
    <div className="param-form">
      {specs.map(p => (
        <div className="pf-row" key={p.name} title={p.description}>
          <label className="pf-name mono">
            {p.name}{p.required && <span className="pf-req"> *</span>}
          </label>
          {p.type === "boolean" ? (
            <select className="select" style={{ flex: 1, minWidth: 0 }}
              value={form[p.name] === undefined ? "" : String(form[p.name])}
              onChange={e => onChange(f => ({ ...f, [p.name]: e.target.value === "" ? undefined : e.target.value === "true" }))}>
              <option value="">（默认，不传）</option>
              <option value="true">true</option>
              <option value="false">false</option>
            </select>
          ) : (
            <input className="input mono" style={{ flex: 1, minWidth: 0 }}
              type={p.type === "integer" || p.type === "number" ? "number" : "text"}
              value={typeof form[p.name] === "boolean" ? "" : (form[p.name] as string | undefined) ?? ""}
              placeholder={p.default !== undefined ? `默认 ${JSON.stringify(p.default)}` : p.description || p.type}
              onChange={e => onChange(f => ({ ...f, [p.name]: e.target.value === "" ? undefined : e.target.value }))} />
          )}
          <span className="pf-type">
            {p.type}{p.default !== undefined ? ` = ${JSON.stringify(p.default)}` : ""} · {p.required ? "必填" : "可选"}
          </span>
        </div>
      ))}
    </div>
  );
}
