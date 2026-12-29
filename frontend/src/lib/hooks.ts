import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export interface Loaded<T> {
  data: T | null;
  error: Error | null;
  loading: boolean;
  reload: () => Promise<void>;
  setData: (update: (old: T | null) => T | null) => void;
}

/**
 * Loads an API resource and keeps it fresh.
 * `interval` gives the delay until the next refresh in ms, or null to stop refreshing.
 * While new data loads, the previous data stays on screen.
 */
export function useApi<T>(path: string | null, interval?: (data: T | null) => number | null): Loaded<T> {
  const [data, setState] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const [loading, setLoading] = useState(path !== null);
  const latest = useRef<T | null>(null);
  const ticket = useRef(0);
  const intervalRef = useRef(interval);
  intervalRef.current = interval;

  const setData = useCallback((update: (old: T | null) => T | null) => {
    latest.current = update(latest.current);
    setState(latest.current);
  }, []);

  const load = useCallback(async () => {
    if (path === null) return;
    const mine = ++ticket.current;
    setLoading(true);
    try {
      const result = await api<T>(path);
      if (mine !== ticket.current) return;
      setData(() => result);
      setError(null);
    } catch (problem) {
      if (mine !== ticket.current) return;
      setError(problem as Error);
    }
    setLoading(false);
  }, [path, setData]);

  // Every load, also one that a component asks for, decides anew whether to keep refreshing:
  // a finished recording is not refreshed, but it must be again once a new job starts.
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const active = useRef(false);
  const reload = useCallback(async () => {
    await load();
    clearTimeout(timer.current);
    const delay = intervalRef.current?.(latest.current) ?? null;
    if (active.current && delay !== null) timer.current = setTimeout(reload, delay);
  }, [load]);

  useEffect(() => {
    active.current = true;
    void reload();
    return () => {
      active.current = false;
      ticket.current++;
      clearTimeout(timer.current);
    };
  }, [reload]);

  return { data, error, loading, reload, setData };
}

export function useDebounced<T>(value: T, delay: number): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), delay);
    return () => clearTimeout(timer);
  }, [value, delay]);
  return settled;
}

export function useTitle(title: string): void {
  useEffect(() => {
    document.title = `${title} – Azərbaycan Speech-to-Text`;
  }, [title]);
}
