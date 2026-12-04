import { useEffect, useState } from "react";
import { apiRequest } from "../services/api.js";

const LOADING = { status: "loading", categories: [] };

export default function useCategories(sessionId) {
  const [result, setResult] = useState(LOADING);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (!sessionId) return;
    const controller = new AbortController();

    async function loadCategories() {
      try {
        const data = await apiRequest("/api/marketplace/categories", {
          signal: controller.signal,
          cache: "no-store",
        });
        if (!Array.isArray(data?.categories)) {
          throw new Error("Invalid categories response");
        }
        const categories = data.categories.filter((category) => category.active === true);
        if (!controller.signal.aborted) {
          setResult({ sessionId, status: "loaded", categories });
        }
      } catch {
        if (!controller.signal.aborted) {
          setResult({ sessionId, status: "error", categories: [] });
        }
      }
    }

    void loadCategories();
    return () => controller.abort();
  }, [attempt, sessionId]);

  function retry() {
    setResult(LOADING);
    setAttempt((previousAttempt) => previousAttempt + 1);
  }

  const { status, categories } = result.sessionId === sessionId ? result : LOADING;
  return { status, categories, retry };
}
