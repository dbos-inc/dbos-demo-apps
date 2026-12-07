import { useCallback, useEffect, useRef, useState } from 'react';

/** Load something now and then again every `interval` ms. Call `refresh` to load it early. */
export function usePolling<T>(load: () => Promise<T>, interval: number) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const loadRef = useRef(load);
  const mounted = useRef(true);
  const latest = useRef(0);

  useEffect(() => {
    loadRef.current = load;
  });

  const refresh = useCallback(async () => {
    const request = ++latest.current;
    // Ignore a slow response if a newer request has been made since
    const isCurrent = () => mounted.current && request === latest.current;
    try {
      const result = await loadRef.current();
      if (isCurrent()) {
        setData(result);
        setError(null);
      }
    } catch (e) {
      if (isCurrent()) setError(e);
    }
  }, []);

  useEffect(() => {
    mounted.current = true;
    let timer: number;
    let stopped = false;
    const tick = async () => {
      await refresh();
      if (!stopped) timer = window.setTimeout(tick, interval);
    };
    tick();
    return () => {
      stopped = true;
      mounted.current = false;
      clearTimeout(timer);
    };
  }, [refresh, interval]);

  return { data, error, refresh };
}
