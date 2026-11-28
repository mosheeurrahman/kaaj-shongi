import { useCallback, useEffect, useRef, useState } from "react";
import { getAppInfo, getHealth } from "../services/api.js";

const POLL_INTERVAL_MS = 30_000;
const REQUEST_TIMEOUT_MS = 10_000;

export default function useBackendHealth() {
  const [result, setResult] = useState({ status: "checking", lastChecked: null });
  const activeRequest = useRef(null);

  const refresh = useCallback(async () => {
    if (activeRequest.current) return;

    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    const request = { controller, timeout };
    activeRequest.current = request;
    setResult((previous) => ({ ...previous, status: "checking" }));

    const responses = await Promise.allSettled([
      getAppInfo(controller.signal),
      getHealth(controller.signal),
    ]);

    window.clearTimeout(timeout);
    if (activeRequest.current !== request) return;
    activeRequest.current = null;

    const successes = responses.filter(({ status }) => status === "fulfilled").length;
    const status = ["offline", "degraded", "online"][successes];
    setResult({ status, lastChecked: new Date() });
  }, []);

  useEffect(() => {
    void refresh();
    const interval = window.setInterval(refresh, POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(interval);
      const request = activeRequest.current;
      activeRequest.current = null;
      if (request) {
        window.clearTimeout(request.timeout);
        request.controller.abort();
      }
    };
  }, [refresh]);

  return { ...result, refresh };
}
