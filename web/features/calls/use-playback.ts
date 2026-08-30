"use client";

import * as React from "react";

export function usePlayback(durationSec: number) {
  const totalMs = durationSec * 1000;
  const [playing, setPlaying] = React.useState(false);
  const [currentMs, setCurrentMs] = React.useState(0);
  const [rate, setRate] = React.useState(1);
  const [volume, setVolume] = React.useState(1);
  const currentRef = React.useRef(0);

  React.useEffect(() => {
    if (!playing) return;
    const started = performance.now();
    const base = currentRef.current;
    let raf = 0;
    const tick = (now: number) => {
      const next = base + (now - started) * rate;
      if (next >= totalMs) {
        currentRef.current = totalMs;
        setCurrentMs(totalMs);
        setPlaying(false);
        return;
      }
      currentRef.current = next;
      setCurrentMs(next);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [playing, rate, totalMs]);

  const seek = React.useCallback(
    (ms: number) => {
      const clamped = Math.max(0, Math.min(ms, totalMs));
      currentRef.current = clamped;
      setCurrentMs(clamped);
    },
    [totalMs],
  );

  const toggle = React.useCallback(() => setPlaying((p) => !p), []);

  return { playing, currentMs, rate, setRate, volume, setVolume, seek, toggle, totalMs };
}
