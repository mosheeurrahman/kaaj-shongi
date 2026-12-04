import assert from "node:assert/strict";
import test from "node:test";
import { ApiError, apiRequest, getHealth } from "../src/services/api.js";
import { createAuthSession } from "../src/services/authSession.js";

const credentials = { email: "fixture@example.test", password: "fixture-password" };
const firstTokens = { access_token: "access-1", refresh_token: "refresh-1" };
const nextTokens = { access_token: "access-2", refresh_token: "refresh-2" };
const userFor = (role) => ({ user_id: `${role}-id`, role, session_id: "session-1" });
const unauthorized = () => Response.json({ detail: "Invalid or expired access token." }, { status: 401 });
const signedOut = { status: "unauthenticated", user: null };

function deferred() {
  let resolve;
  const promise = new Promise((finish) => { resolve = finish; });
  return { promise, resolve };
}

function setup(t, handleRequest, role = "customer") {
  const requests = [];
  const changes = [];
  const originalFetch = globalThis.fetch;
  const user = userFor(role);
  t.after(() => { globalThis.fetch = originalFetch; });
  globalThis.fetch = async (url, options) => {
    const request = {
      path: new URL(url).pathname,
      method: options.method,
      authorization: options.headers.get("Authorization"),
      body: options.body === undefined ? undefined : JSON.parse(options.body),
    };
    requests.push(request);
    const response = await handleRequest?.(request);
    if (response) return response;

    if (request.path === `/api/auth/${role}/login`) return Response.json(firstTokens);
    if (request.path === `/api/auth/${role}/signup`) return Response.json(firstTokens, { status: 201 });
    if (request.path === "/api/auth/me") {
      assert.match(request.authorization, /^Bearer access-[12]$/);
      return Response.json(user);
    }
    if (request.path === "/api/auth/logout") return Response.json({ message: "Successfully logged out." });
    assert.fail(`Unexpected request ${request.path}`);
  };
  const auth = createAuthSession((state) => changes.push(state));
  return { auth, requests, changes, user };
}

for (const role of ["customer", "provider"]) {
  test(`${role} login and current-user loading`, async (t) => {
    const { auth, requests, changes, user } = setup(t, undefined, role);
    assert.deepEqual(await auth.login(role, credentials), user);
    assert.deepEqual(requests.slice(0, 2), [
      { path: `/api/auth/${role}/login`, method: "POST", authorization: null, body: credentials },
      { path: "/api/auth/me", method: "GET", authorization: "Bearer access-1", body: undefined },
    ]);
    assert.deepEqual(changes, [{ status: "authenticating", user: null }, { status: "authenticated", user }]);
    assert.deepEqual(await auth.loadCurrentUser(), user);
    assert.equal(requests.filter((request) => request.path === "/api/auth/me").length, 2);
  });

  test(`${role} signup sends only its supported fields and loads the account`, async (t) => {
    const { auth, requests, changes, user } = setup(t, undefined, role);
    const fields = { ...credentials, name: "Fixture Name", phone_no: "01234", address: "Fixture Address" };
    const bio = "Provider bio";
    assert.deepEqual(await auth.signup(role, { ...fields, bio, role: "ignored" }), user);
    assert.deepEqual(requests[0], {
      path: `/api/auth/${role}/signup`, method: "POST", authorization: null,
      body: role === "provider" ? { ...fields, bio } : fields,
    });
    assert.deepEqual(changes.at(-1), { status: "authenticated", user });
  });
}

test("credential validation keeps FastAPI field messages and omits the echoed password", async (t) => {
  const fieldError = { loc: ["body", "password"], msg: "Invalid length", type: "string_too_short" };
  const { auth, changes, requests } = setup(t, (request) => {
    if (request.path.endsWith("/signup")) {
      return Response.json({ detail: [{ ...fieldError, input: credentials.password }] }, { status: 422 });
    }
  });
  await assert.rejects(auth.signup("customer", { ...credentials, name: "Fixture" }), (error) => {
    assert.ok(error instanceof ApiError);
    assert.equal(error.status, 422);
    assert.deepEqual(error.detail, [fieldError]);
    return true;
  });
  assert.deepEqual(changes.at(-1), signedOut);
  assert.equal(requests.length, 1);
});

test("a 401 rotates tokens and retries the original request once", async (t) => {
  const { auth, requests } = setup(t, (request) => {
    if (request.path === "/api/auth/refresh") return Response.json(nextTokens);
    if (request.path === "/api/protected") {
      return request.authorization === "Bearer access-1" ? unauthorized() : Response.json({ ok: true });
    }
  });
  await auth.login("customer", credentials);
  assert.deepEqual(await auth.authenticatedRequest("/api/protected", { method: "PATCH", body: { test: true } }), { ok: true });
  assert.deepEqual(requests.slice(2), [
    { path: "/api/protected", method: "PATCH", authorization: "Bearer access-1", body: { test: true } },
    { path: "/api/auth/refresh", method: "POST", authorization: null, body: { refresh_token: "refresh-1" } },
    { path: "/api/protected", method: "PATCH", authorization: "Bearer access-2", body: { test: true } },
  ]);
  await auth.logout();
  assert.deepEqual(requests.at(-1).body, { refresh_token: "refresh-2" });
});

test("concurrent 401s and a late 401 use the same refresh", async (t) => {
  const refreshStarted = deferred();
  const releaseRefresh = deferred();
  const releaseLate401 = deferred();
  const { auth, requests } = setup(t, async (request) => {
    if (request.path === "/api/auth/refresh") {
      refreshStarted.resolve();
      await releaseRefresh.promise;
      return Response.json(nextTokens);
    }
    if (request.path.startsWith("/api/protected/")) {
      if (request.authorization === "Bearer access-2") return Response.json({ path: request.path });
      if (request.path.endsWith("/late")) await releaseLate401.promise;
      return unauthorized();
    }
  });
  await auth.login("customer", credentials);
  const first = auth.authenticatedRequest("/api/protected/first");
  const second = auth.authenticatedRequest("/api/protected/second");
  const late = auth.authenticatedRequest("/api/protected/late");
  await refreshStarted.promise;
  releaseRefresh.resolve();
  await Promise.all([first, second]);
  releaseLate401.resolve();
  await late;
  assert.equal(requests.filter((request) => request.path === "/api/auth/refresh").length, 1);
  assert.equal(requests.filter((request) => request.path.startsWith("/api/protected/")).length, 6);
});

test("failed refresh signs out and fails all waiting requests without replay", async (t) => {
  const { auth, requests, changes } = setup(t, (request) => {
    if (request.path === "/api/protected") return unauthorized();
    if (request.path === "/api/auth/refresh") {
      return Response.json({ detail: "Invalid or expired refresh token." }, { status: 401 });
    }
  });
  await auth.login("customer", credentials);
  const results = await Promise.allSettled([
    auth.authenticatedRequest("/api/protected"),
    auth.authenticatedRequest("/api/protected"),
  ]);
  assert.ok(results.every((item) => item.status === "rejected" && item.reason.status === 401));
  assert.deepEqual(changes.at(-1), signedOut);
  assert.equal(requests.filter((request) => request.path === "/api/auth/refresh").length, 1);
  assert.equal(requests.filter((request) => request.path === "/api/protected").length, 2);
  await assert.rejects(auth.authenticatedRequest("/api/protected"), { status: 401 });
  assert.equal(requests.filter((request) => request.path === "/api/protected").length, 2);
});

test("a retry that also receives 401 stops after one refresh and one retry", async (t) => {
  const { auth, requests, changes } = setup(t, (request) => {
    if (request.path === "/api/protected") return unauthorized();
    if (request.path === "/api/auth/refresh") return Response.json(nextTokens);
  });
  await auth.login("customer", credentials);
  await assert.rejects(auth.authenticatedRequest("/api/protected"), { status: 401 });
  assert.deepEqual(requests.slice(2).map((request) => request.path),
    ["/api/protected", "/api/auth/refresh", "/api/protected"]);
  assert.deepEqual(changes.at(-1), signedOut);
});

test("a 403 is returned without refresh or logout", async (t) => {
  const { auth, requests, changes, user } = setup(t, (request) => {
    if (request.path === "/api/protected") {
      return Response.json({ detail: "Forbidden." }, { status: 403 });
    }
  });
  await auth.login("customer", credentials);
  await assert.rejects(auth.authenticatedRequest("/api/protected"), { status: 403, detail: "Forbidden." });
  assert.equal(requests.length, 3);
  assert.deepEqual(changes.at(-1), { status: "authenticated", user });
});

test("logout during refresh clears the user immediately and revokes the rotated session", async (t) => {
  const refreshStarted = deferred();
  const releaseRefresh = deferred();
  const { auth, requests, changes } = setup(t, async (request) => {
    if (request.path === "/api/protected") return unauthorized();
    if (request.path === "/api/auth/refresh") {
      refreshStarted.resolve();
      await releaseRefresh.promise;
      return Response.json(nextTokens);
    }
  });
  await auth.login("customer", credentials);
  const inFlight = assert.rejects(auth.authenticatedRequest("/api/protected"), { status: 401 });
  await refreshStarted.promise;
  const logout = auth.logout();
  assert.deepEqual(changes.at(-1), signedOut);
  releaseRefresh.resolve();
  await Promise.all([inFlight, logout]);
  assert.deepEqual(requests.slice(2).map(({ path, body }) => ({ path, body })), [
    { path: "/api/protected", body: undefined },
    { path: "/api/auth/refresh", body: { refresh_token: "refresh-1" } },
    { path: "/api/auth/logout", body: { refresh_token: "refresh-2" } },
  ]);
});

test("public requests remain anonymous even during a session and never trigger refresh", async (t) => {
  const { auth, requests } = setup(t, (request) => {
    if (request.path === "/api/health") {
      return Response.json({ status: "ok", uptimeSeconds: 1, timestamp: "2026-12-05T00:00:00Z" });
    }
    if (request.path === "/api/public") return unauthorized();
  });
  assert.equal((await getHealth()).status, "ok");
  await auth.login("customer", credentials);
  assert.equal((await getHealth()).status, "ok");
  await assert.rejects(apiRequest("/api/public"), { status: 401 });
  assert.ok(requests.filter((request) => request.path === "/api/health" || request.path === "/api/public")
    .every((request) => request.authorization === null));
  assert.equal(requests.filter((request) => request.path === "/api/auth/refresh").length, 0);
});
