// A piece of state remembered in this browser (localStorage). Falls back gracefully if storage is blocked.
import { useCallback, useState } from "react";

export function useStored<T>(key: string, initial: T): [T, (v: T) => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = localStorage.getItem(key);
      return raw === null ? initial : (JSON.parse(raw) as T);
    } catch {
      return initial;
    }
  });
  const set = useCallback((v: T) => {
    setValue(v);
    try {
      localStorage.setItem(key, JSON.stringify(v));
    } catch {
      /* storage unavailable: fine, it just won't be remembered */
    }
  }, [key]);
  return [value, set];
}
