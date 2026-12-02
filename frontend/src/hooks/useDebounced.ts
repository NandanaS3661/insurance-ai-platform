import { useEffect, useState } from 'react';

/** The value after it has stopped changing for `delay` ms (SDD §8.5: SearchInput 400 ms). */
export function useDebounced<T>(value: T, delay = 400): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const id = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(id);
  }, [value, delay]);
  return debounced;
}
