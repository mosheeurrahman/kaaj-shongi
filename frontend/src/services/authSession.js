import { ApiError, apiRequest } from "./api.js";

const ROLES = ["customer", "provider"];

function readTokenPair(data) {
  if (typeof data?.access_token !== "string" || !data.access_token ||
      typeof data?.refresh_token !== "string" || !data.refresh_token) {
    throw new Error("The API returned invalid session tokens.");
  }
  return { accessToken: data.access_token, refreshToken: data.refresh_token };
}

async function postAuth(path, body) {
  try {
    return await apiRequest(`/api/auth/${path}`, { method: "POST", body });
  } catch (error) {
    if (error instanceof ApiError && Array.isArray(error.detail)) {
      // FastAPI validation errors can echo submitted credentials in their input field.
      const detail = error.detail.map(({ loc, msg, type }) => ({ loc, msg, type }));
      throw new ApiError(error.message, error.status, detail);
    }
    throw error;
  }
}

export function createAuthSession(onChange) {
  let activeSession = null;

  function clearSession(session) {
    if (activeSession === session) {
      activeSession = null;
      onChange({ status: "unauthenticated", user: null });
    }
  }

  function refreshTokens(session, rejectedTokens) {
    if (session.refreshPromise) return session.refreshPromise;
    // A late 401 may belong to the pair an earlier request already replaced.
    if (session.tokens !== rejectedTokens) return session.tokens;

    session.refreshPromise = postAuth("refresh", { refresh_token: rejectedTokens.refreshToken })
      .then((data) => {
        session.tokens = readTokenPair(data);
        return session.tokens;
      })
      .catch((error) => {
        clearSession(session);
        throw error;
      })
      .finally(() => {
        session.refreshPromise = null;
      });

    return session.refreshPromise;
  }

  async function authenticatedRequest(path, options = {}) {
    const session = activeSession;
    if (!session?.tokens) throw new ApiError("Authentication required.", 401);

    async function send(tokens) {
      options.signal?.throwIfAborted();
      if (activeSession !== session) throw new ApiError("The session has ended.", 401);
      const data = await apiRequest(path, { ...options, accessToken: tokens.accessToken });
      if (activeSession !== session) throw new ApiError("The session has ended.", 401);
      return data;
    }

    const tokens = await (session.refreshPromise ?? session.tokens);
    try {
      return await send(tokens);
    } catch (error) {
      if (error?.status !== 401 || activeSession !== session) throw error;
      options.signal?.throwIfAborted();
    }

    const renewedTokens = await refreshTokens(session, tokens);
    try {
      return await send(renewedTokens);
    } catch (error) {
      if (error?.status === 401 && !session.refreshPromise && session.tokens === renewedTokens) {
        clearSession(session);
      }
      throw error;
    }
  }

  async function loadCurrentUser() {
    const session = activeSession;
    const data = await authenticatedRequest("/api/auth/me", { cache: "no-store" });
    if (typeof data?.user_id !== "string" || typeof data.session_id !== "string" ||
        !ROLES.includes(data.role)) {
      throw new Error("The API returned an invalid account.");
    }
    if (activeSession !== session) throw new ApiError("The session has ended.", 401);
    const user = { user_id: data.user_id, role: data.role, session_id: data.session_id };
    onChange({ status: "authenticated", user });
    return user;
  }

  async function authenticate(role, action, body) {
    if (!ROLES.includes(role)) throw new Error("Choose a customer or provider account.");
    if (activeSession) throw new Error("An account is already signed in or signing in.");

    const session = { tokens: null, refreshPromise: null };
    activeSession = session;
    onChange({ status: "authenticating", user: null });
    try {
      const tokens = readTokenPair(await postAuth(`${role}/${action}`, body));
      if (activeSession !== session) {
        void postAuth("logout", { refresh_token: tokens.refreshToken }).catch(() => {});
        throw new ApiError("The session has ended.", 401);
      }
      session.tokens = tokens;
      return await loadCurrentUser();
    } catch (error) {
      if (activeSession === session && session.tokens) {
        void postAuth("logout", { refresh_token: session.tokens.refreshToken }).catch(() => {});
      }
      clearSession(session);
      throw error;
    }
  }

  function login(role, { email, password }) {
    return authenticate(role, "login", { email, password });
  }

  function signup(role, { name, email, password, phone_no, address, bio }) {
    const body = { name, email, password, phone_no, address };
    if (role === "provider") body.bio = bio;
    return authenticate(role, "signup", body);
  }

  async function logout() {
    const session = activeSession;
    if (!session) return;

    clearSession(session);
    // If a refresh already started, revoke the rotated token when it finishes.
    if (session.refreshPromise) await session.refreshPromise.catch(() => {});
    if (session.tokens) {
      await postAuth("logout", { refresh_token: session.tokens.refreshToken });
    }
  }

  return { login, signup, logout, loadCurrentUser, authenticatedRequest };
}
