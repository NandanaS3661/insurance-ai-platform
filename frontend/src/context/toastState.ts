import { createContext } from 'react';

export type ToastSeverity = 'success' | 'info' | 'warning' | 'error';
export type Notify = (message: string, severity?: ToastSeverity) => void;

export const ToastContext = createContext<Notify>(() => undefined);
