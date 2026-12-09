/**
 * Timer — an invisible component that fires a server callback at a regular
 * interval.  Renders nothing in the DOM.
 */

import { useEffect, useRef } from 'react';

export interface TimerProps {
  /** Milliseconds between ticks (>= 100). */
  interval?: number;
  /** When false the timer is paused. */
  enabled?: boolean;
  /** Callback fired on each tick. Resolved from a server Callback action ref. */
  onTick?: () => void;
}

const MIN_INTERVAL_MS = 100;
const MAX_INTERVAL_MS = 2_147_483_647;
const DEFAULT_INTERVAL_MS = 1000;

export function Timer({ interval = DEFAULT_INTERVAL_MS, enabled = true, onTick }: TimerProps) {
  // Keep a stable ref to the latest onTick so the interval closure never
  // captures a stale version.
  const onTickRef = useRef(onTick);
  useEffect(() => {
    onTickRef.current = onTick;
  });

  const hasOnTick = Boolean(onTick);
  const safeInterval =
    typeof interval === 'number' && Number.isFinite(interval)
      ? Math.min(Math.max(interval, MIN_INTERVAL_MS), MAX_INTERVAL_MS)
      : DEFAULT_INTERVAL_MS;

  useEffect(() => {
    if (!enabled || !hasOnTick) return;

    const id = setInterval(() => {
      onTickRef.current?.();
    }, safeInterval);

    return () => clearInterval(id);
  }, [enabled, safeInterval, hasOnTick]);

  return null;
}
