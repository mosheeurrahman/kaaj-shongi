import { useCallback, useEffect, useRef, useState } from "react";
import { getBookingProgress, getBookingProgressStreamUrl } from "../services/bookingRequestService.js";
import { useAuth } from "./useAuth.js";
import { watchBookingProgress } from "../services/bookingProgressConnection.js";

const RENEW_BEFORE_EXPIRY_MS = 30000;

export function useBookingProgress(bookingId) {
  const { status, account, accessToken, expiresAt, renewAccessSession } = useAuth();
  const scope = status === "authenticated" && bookingId ? `${account.role}:${account.id}:${bookingId}` : null;
  const [result, setResult] = useState(null);
  const refreshRequest = useRef(null);
  const refresh = useCallback(() => refreshRequest.current?.(), []);

  useEffect(() => {
    if (!scope || !expiresAt) return;
    const remaining = Math.max(0, expiresAt - Date.now());
    const timer = window.setTimeout(renewAccessSession, remaining - Math.min(remaining / 2, RENEW_BEFORE_EXPIRY_MS));
    return () => window.clearTimeout(timer);
  }, [scope, expiresAt, renewAccessSession]);

  useEffect(() => {
    if (!scope) return;

    const connection = watchBookingProgress({
      bookingId,
      readSnapshotRequest: (signal) => getBookingProgress(bookingId, signal),
      openSocket: () => new WebSocket(getBookingProgressStreamUrl(bookingId)),
      readToken: () => sessionStorage.getItem("access_token"),
      onProgress: (fields) => setResult((previous) => ({
        ...((previous?.scope === scope && previous.accessToken === accessToken && previous) || {}),
        scope, accessToken, ...fields,
      })),
    });
    refreshRequest.current = connection.refresh;
    return () => {
      refreshRequest.current = null;
      connection.stop();
    };
  }, [bookingId, scope, accessToken]);

  const current = result?.scope === scope && result?.accessToken === accessToken ? result : null;
  return { ...current, isLoading: Boolean(scope && !current?.data && !current?.error), refresh };
}
