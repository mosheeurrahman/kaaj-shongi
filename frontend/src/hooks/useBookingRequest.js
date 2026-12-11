import { useEffect, useState } from "react";

export function useBookingRequest(load, { keepData = false } = {}) {
  const [result, setResult] = useState(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!load) return;
    const controller = new AbortController();

    async function run() {
      try {
        const data = await load(controller.signal);
        if (!controller.signal.aborted) setResult({ load, attempt, data });
      } catch (error) {
        if (!controller.signal.aborted) setResult({ load, attempt, error });
      }
    }

    run();
    return () => controller.abort();
  }, [load, attempt]);

  const latest = result?.load === load ? result : null;
  const current = latest?.attempt === attempt ? latest : null;

  return {
    data: keepData ? latest?.data : current?.data,
    error: current?.error,
    isLoading: Boolean(load) && !current,
    retry: () => setAttempt((previous) => previous + 1),
  };
}
