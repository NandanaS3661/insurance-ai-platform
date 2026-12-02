import { useContext } from 'react';
import { ToastContext, type Notify } from '../context/toastState';

export function useToast(): Notify {
  return useContext(ToastContext);
}
