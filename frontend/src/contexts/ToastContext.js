import React, { createContext, useContext, useState, useCallback, useMemo, useRef, useEffect } from 'react';
import { CheckCircle, XCircle, Info, X } from 'lucide-react';

const ToastContext = createContext(null);

const ICONS = { success: CheckCircle, error: XCircle, info: Info };

const STYLES = {
  success: 'border-green-500/30 text-green-400',
  error: 'border-red-500/30 text-red-400',
  info: 'border-blue-500/30 text-blue-400',
};

const DEFAULT_DURATION = 4000;

let nextId = 1;

export function ToastProvider({ children }) {
  const [toasts, setToasts] = useState([]);

  const removeToast = useCallback((id) => {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }, []);

  const showToast = useCallback((message, type = 'info', duration = DEFAULT_DURATION) => {
    const id = nextId++;
    setToasts((prev) => [...prev, { id, message, type, duration }]);
    return id;
  }, []);

  // Stable identity, so effects that depend on toast do not rerun on every render
  const toast = useMemo(() => ({
    show: showToast,
    success: (message, duration) => showToast(message, 'success', duration),
    error: (message, duration) => showToast(message, 'error', duration),
    info: (message, duration) => showToast(message, 'info', duration),
  }), [showToast]);

  return (
    <ToastContext.Provider value={toast}>
      {children}
      <div className="fixed top-4 right-4 z-[100] flex flex-col gap-2 w-80 max-w-[calc(100vw-2rem)] pointer-events-none">
        {toasts.map((t) => (
          <Toast key={t.id} {...t} onClose={() => removeToast(t.id)} />
        ))}
      </div>
    </ToastContext.Provider>
  );
}

function Toast({ message, type, duration, onClose }) {
  const timerRef = useRef(null);
  const remainingRef = useRef(duration);
  const startRef = useRef(Date.now());

  const start = useCallback(() => {
    if (remainingRef.current <= 0) return;
    startRef.current = Date.now();
    timerRef.current = setTimeout(onClose, remainingRef.current);
  }, [onClose]);

  const pause = useCallback(() => {
    clearTimeout(timerRef.current);
    remainingRef.current -= Date.now() - startRef.current;
  }, []);

  useEffect(() => {
    start();
    return () => clearTimeout(timerRef.current);
  }, [start]);

  const Icon = ICONS[type] || Info;

  return (
    <div
      onMouseEnter={pause}
      onMouseLeave={start}
      className={`glass rounded-lg p-3 pr-8 shadow-lg flex items-start gap-2.5 relative animate-toast-in border pointer-events-auto ${STYLES[type] || STYLES.info}`}
    >
      <Icon className="w-5 h-5 flex-shrink-0 mt-0.5" />
      <p className="text-sm text-white leading-snug break-words">{message}</p>
      <button onClick={onClose} className="absolute top-2 right-2 text-dark-400 hover:text-white">
        <X className="w-4 h-4" />
      </button>
    </div>
  );
}

export const useToast = () => useContext(ToastContext);
