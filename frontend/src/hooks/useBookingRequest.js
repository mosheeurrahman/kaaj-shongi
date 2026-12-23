import { useCallback, useEffect, useState } from "react";
import { isBookingAccessError } from "../utils/bookingAccess.js";

export function useBookingRequest(load, { keepData = false, refreshIntervalMs = 0, refreshKey = null } = {}) {
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const retry = useCallback(() => setAttempt((previous) => previous + 1), []);
  if (!load && result) setResult(null);

  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();
    let refreshTimer;
    let refreshDue = false;

    function refreshWhenVisible() {
      if (!refreshDue || document.hidden) return;
      refreshDue = false;
      run();
    }

    async function run() {
      let accessDenied = false;
      try {
        const data = await load(controller.signal);
        if (!controller.signal.aborted) setResult({ load, attempt, refreshKey, data });
      } catch (error) {
        accessDenied = isBookingAccessError(error);
        if (!controller.signal.aborted) {
          setResult((previous) => ({
            load, attempt, refreshKey, error,
            data: !accessDenied && keepData && previous?.load === load ? previous.data : undefined,
          }));
        }
      } finally {
        if (refreshIntervalMs && !accessDenied && !controller.signal.aborted) {
          refreshTimer = window.setTimeout(() => {
            refreshDue = true;
            refreshWhenVisible();
          }, refreshIntervalMs);
        }
      }
    }

    if (refreshIntervalMs) document.addEventListener("visibilitychange", refreshWhenVisible);
    run();
    return () => {
      document.removeEventListener("visibilitychange", refreshWhenVisible);
      controller.abort();
      window.clearTimeout(refreshTimer);
    };
  }, [load, attempt, refreshIntervalMs, refreshKey, keepData]);

  const latest = result?.load === load ? result : null;
  const current = latest?.attempt === attempt && latest?.refreshKey === refreshKey ? latest : null;

  return {
    data: keepData ? latest?.data : current?.data,
    error: current?.error,
    isLoading: Boolean(load) && !current,
    retry,
  };
}

// Both detail pages refresh disputes on focus. OTP details are relevant only during verification.
export function useBookingFocusRefresh(enabled, awaitingOtp, refreshCompletion, refreshDisputes) {
  useEffect(() => {
    if (!enabled) return;
    function refreshOnFocus() {
      if (awaitingOtp) refreshCompletion();
      refreshDisputes();
    }
    window.addEventListener("focus", refreshOnFocus);
    return () => window.removeEventListener("focus", refreshOnFocus);
  }, [enabled, awaitingOtp, refreshCompletion, refreshDisputes]);
}
