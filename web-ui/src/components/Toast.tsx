// Toast 上下文：全局轻提示（右下角，2.2s 自动消失）
import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from "react";
import { IconCheck } from "./icons";

interface ToastState {
  showToast: (msg: string) => void;
}

const ToastContext = createContext<ToastState>({ showToast: () => {} });

export function useToast() {
  return useContext(ToastContext);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState<string | null>(null);
  const timer = useRef<number | undefined>(undefined);

  const showToast = useCallback((m: string) => {
    setMsg(m);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setMsg(null), 2200);
  }, []);

  return (
    <ToastContext.Provider value={{ showToast }}>
      {children}
      {msg && <div className="toast"><IconCheck size={14} />{msg}</div>}
    </ToastContext.Provider>
  );
}
