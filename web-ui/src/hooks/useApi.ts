// 数据获取 hooks：useApi（单次请求）与 usePoll（轮询，后台刷新不打断界面）
import { useCallback, useEffect, useRef, useState } from "react";

export interface ApiState<T> {
  data: T | null;
  error: Error | null;
  loading: boolean; // 仅首次加载为 true（后台刷新保持旧数据）
  reload: () => void;
}

export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(true);
  const fnRef = useRef(fn);
  fnRef.current = fn;

  const reload = useCallback((silent = false) => {
    if (!silent) setLoading(true);
    fnRef.current()
      .then(d => { setData(d); setError(null); })
      .catch(e => setError(e as Error))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, loading, reload: () => reload(false) };
}

export function usePoll<T>(fn: () => Promise<T>, deps: unknown[] = [], ms = 3000): ApiState<T> {
  const state = useApi(fn, deps);
  const reloadRef = useRef(state.reload);
  reloadRef.current = state.reload;

  useEffect(() => {
    const t = setInterval(() => {
      if (document.visibilityState === "visible") reloadRef.current();
    }, ms);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ms]);

  return state;
}
