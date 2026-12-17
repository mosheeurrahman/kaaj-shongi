import { isBookingAccessError } from "../utils/bookingAccess.js";

const FALLBACK_INTERVAL_MS = 5000;
const CONNECT_TIMEOUT_MS = 8000;
const IDLE_TIMEOUT_MS = 12000;
const REQUEST_TIMEOUT_MS = 10000;

export function watchBookingProgress({ bookingId, readSnapshotRequest, openSocket, readToken, onProgress }) {
  let stopped = false;
  let online = false;
  let socket;
  let request;
  let reconnectTimer;
  let connectTimer;
  let rejectedToken;
  let reconnectDelay = 1000;

  function scheduleReconnect() {
    if (stopped || reconnectTimer || socket) return;
    reconnectTimer = window.setTimeout(() => {
      reconnectTimer = undefined;
      connect();
    }, reconnectDelay);
    reconnectDelay = Math.min(reconnectDelay * 2, 30000);
  }

  async function readSnapshot() {
    if (stopped) return;
    if (request) return request.done;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(new DOMException("Booking progress request timed out.", "TimeoutError")), REQUEST_TIMEOUT_MS);
    const done = fetchSnapshot(controller).finally(() => window.clearTimeout(timeout));
    request = { controller, done };
    return done;
  }

  async function fetchSnapshot(controller) {
    try {
      const data = await readSnapshotRequest(controller.signal);
      if (!controller.signal.aborted) {
        onProgress({ data, error: null });
        // HTTP can already have a renewed token while the rejected socket used the old one.
        if (readToken() !== rejectedToken) scheduleReconnect();
      }
    } catch (error) {
      if (controller.signal.aborted) {
        if (!stopped && !online && controller.signal.reason?.name === "TimeoutError") {
          onProgress({ error: controller.signal.reason });
        }
        return;
      }
      if (isBookingAccessError(error)) {
        onProgress({ data: null, error, online: false });
        stop();
      } else if (!online) {
        onProgress({ error });
      }
    } finally {
      if (request?.controller === controller) request = undefined;
    }
  }

  function connect() {
    if (stopped || socket) return;
    const token = readToken();
    if (!token || token === rejectedToken) return;

    let connection;
    try {
      connection = openSocket();
    } catch {
      scheduleReconnect();
      return;
    }
    socket = connection;

    function watchConnection(timeout) {
      window.clearTimeout(connectTimer);
      connectTimer = window.setTimeout(() => {
        disconnect();
        connection.close();
      }, timeout);
    }

    function disconnect(event) {
      if (socket !== connection) return;
      socket = undefined;
      window.clearTimeout(connectTimer);
      if (stopped) return;
      online = false;
      if (event?.code === 1008) rejectedToken = token;
      onProgress({ online: false });
      readSnapshot();
      if (!rejectedToken || readToken() !== rejectedToken) scheduleReconnect();
    }

    watchConnection(CONNECT_TIMEOUT_MS);
    connection.onopen = () => connection.send(JSON.stringify({ type: "authenticate", access_token: token }));
    connection.onmessage = (event) => {
      if (stopped || socket !== connection) return;
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        connection.close();
        return;
      }
      if (message?.type === "heartbeat" && online) {
        watchConnection(IDLE_TIMEOUT_MS);
        return;
      }
      if (message?.type !== "booking_progress" || message.data?.booking_id?.toLowerCase() !== bookingId.toLowerCase()) return;

      watchConnection(IDLE_TIMEOUT_MS);
      online = true;
      rejectedToken = undefined;
      reconnectDelay = 1000;
      request?.controller.abort();
      request = undefined;
      onProgress({ data: message.data, error: null, online: true });
    };
    connection.onclose = disconnect;
  }

  const fallbackTimer = window.setInterval(() => {
    if (!online && document.visibilityState === "visible") readSnapshot();
  }, FALLBACK_INTERVAL_MS);

  function stop() {
    stopped = true;
    request?.controller.abort();
    window.clearTimeout(connectTimer);
    window.clearTimeout(reconnectTimer);
    window.clearInterval(fallbackTimer);
    if (socket) {
      socket.onopen = null;
      socket.onmessage = null;
      socket.onclose = null;
      socket.close();
    }
  }

  readSnapshot();
  connect();
  return { refresh: readSnapshot, stop };
}
