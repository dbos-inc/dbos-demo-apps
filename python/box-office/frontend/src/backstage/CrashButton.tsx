import { useEffect, useState } from 'react';
import { api } from '../api';

/** Crashes the app, to show that DBOS recovers its workflows when you start it again */
export function CrashButton({ onRecovered }: { onRecovered: () => void }) {
  const [crashed, setCrashed] = useState(false);

  // It's down until it answers again
  useEffect(() => {
    if (!crashed) return;
    let stopped = false;
    let timer: number;
    const check = async () => {
      try {
        await api.events();
        if (stopped) return;
        setCrashed(false);
        onRecovered();
      } catch {
        if (!stopped) timer = window.setTimeout(check, 500);
      }
    };
    check();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [crashed, onRecovered]);

  const crash = async () => {
    // The app never answers this request, so it always fails
    await api.crash().catch(() => {});
    setCrashed(true);
  };

  return (
    <button className="danger" disabled={crashed} onClick={crash}>
      {crashed ? 'Crashed. Start the app again' : 'Crash this app'}
    </button>
  );
}
