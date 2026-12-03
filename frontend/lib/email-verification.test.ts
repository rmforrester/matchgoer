import assert from "node:assert/strict";
import test from "node:test";
import type { SupabaseClient } from "@supabase/supabase-js";
import { signupVerificationRedirect, signupReturnRoute, verificationLanding, verificationAppLink, validateSignupSession, VERIFICATION_PAGE } from "./email-verification.ts";

function storage() {
  const values = new Map<string, string>();
  return { getItem: (key: string) => values.get(key) ?? null, setItem: (key: string, value: string) => { values.set(key, value); }, removeItem: (key: string) => { values.delete(key); } };
}

test("native signup and resend use public HTTPS; private continuity stays on device", () => {
  const local = storage();
  assert.equal(signupVerificationRedirect("capacitor://localhost", "/fixture/42", "private-handoff", true, local, 1000), VERIFICATION_PAGE);
  const link = verificationAppLink({ kind: "continue", code: "one-time-code" });
  assert.ok(!link.includes("handoff"));
  const route = signupReturnRoute(link, local, 1001)!;
  assert.ok(route.startsWith("/auth/callback?"));
  const query = new URL(route, "https://test.invalid").searchParams;
  assert.equal(query.get("code"), "one-time-code");
  assert.equal(query.get("handoff"), "private-handoff");
  assert.equal(query.get("returnTo"), "/fixture/42");
});

test("normal web signup callback is unchanged", () => {
  assert.equal(signupVerificationRedirect("https://beta.matchgoer.com", "/account", "handoff", false),
    "https://beta.matchgoer.com/auth/callback?returnTo=%2Faccount&handoff=handoff");
});

test("page states are useful without asserting unauthenticated success", () => {
  assert.deepEqual(verificationLanding("?code=code", ""), { kind: "continue", code: "code" });
  assert.deepEqual(verificationLanding("", "#error=access_denied&error_code=otp_expired"), { kind: "expired" });
  assert.deepEqual(verificationLanding("?error=access_denied", ""), { kind: "invalid" });
  assert.deepEqual(verificationLanding("", ""), { kind: "missing" });
});

test("duplicate codes, bearer tokens and malformed codes never enter the app link", () => {
  for (const [search, hash] of [["?code=a&code=b", ""], ["?access_token=secret", ""], ["", "#refresh_token=secret"], ["?code=bad%20code", ""]]) {
    assert.deepEqual(verificationLanding(search, hash), { kind: "invalid" });
  }
});

test("expired/replayed links have login and request-fresh-link actions", () => {
  const local = storage();
  assert.ok(signupReturnRoute(verificationAppLink({ kind: "expired" }, "signin"), local)!.startsWith("/signin?"));
  assert.ok(signupReturnRoute(verificationAppLink({ kind: "invalid" }, "confirm"), local)!.startsWith("/auth/confirm?"));
});

test("new device or expired local continuity requires normal login", () => {
  const local = storage(), link = verificationAppLink({ kind: "continue", code: "valid-code" });
  assert.ok(signupReturnRoute(link, local, 1000)!.startsWith("/signin?"));
  signupVerificationRedirect("capacitor://localhost", "/fixture/1", "handoff", true, local, 1000);
  assert.ok(signupReturnRoute(link, local, 3601001)!.startsWith("/signin?"));
});

test("Google and recovery callbacks remain on their existing handler", () => {
  assert.equal(signupReturnRoute("com.matchgoer.app://auth/callback?code=oauth", storage()), null);
});

test("hostile callback destinations/fields are rejected", () => {
  for (const url of ["https://evil.test/auth/callback?flow=signup&code=x", "com.matchgoer.app://auth/other?flow=signup&code=x", "com.matchgoer.app://auth/callback?flow=signup&code=x&access_token=bad", "com.matchgoer.app://auth/callback?flow=signup&flow=signup&code=x", "com.matchgoer.app://auth/callback?flow=signup&action=signin&code=x", "com.matchgoer.app://auth/callback?flow=signup&code=x#access_token=bad"]) {
    assert.throws(() => signupReturnRoute(url, storage()));
  }
});

test("a malicious remembered return URL cannot leave Matchgoer", () => {
  const local = storage();
  signupVerificationRedirect("capacitor://localhost", "https://evil.test", "handoff", true, local, 1000);
  const route = signupReturnRoute(verificationAppLink({ kind: "continue", code: "code" }), local, 1001)!;
  assert.equal(new URL(route, "https://test.invalid").searchParams.get("returnTo"), "/my-football?tab=interested");
});

test("successful PKCE exchange requires server-confirmed matching email owner", async () => {
  const calls: string[] = [];
  const session = { user: { id: "owner" }, access_token: "synthetic" };
  const client = { auth: {
    exchangeCodeForSession: async (code: string) => { calls.push(code); return { data: { session }, error: null }; },
    getUser: async () => { calls.push("verify-user"); return { data: { user: { id: "owner", email_confirmed_at: "2026-11-21" } }, error: null }; },
  } } as unknown as SupabaseClient;
  assert.equal(await validateSignupSession(client, "code"), session);
  assert.deepEqual(calls, ["code", "verify-user"]);
});

test("expired/used exchange cannot be converted into success by an existing session", async () => {
  const error = { code: "otp_expired" };
  const client = { auth: {
    exchangeCodeForSession: async () => ({ error }),
    getUser: async () => { throw new Error("must not check an unrelated existing session"); },
  } } as unknown as SupabaseClient;
  await assert.rejects(validateSignupSession(client, "used-code"), e => e === error);
});

test("unconfirmed and mismatched account identities cannot show success", async () => {
  for (const user of [{ id: "owner", email_confirmed_at: null }, { id: "other", email_confirmed_at: "2026-11-21" }]) {
    const client = { auth: { exchangeCodeForSession: async () => ({ data: { session: { user: { id: "owner" } } }, error: null }),
      getUser: async () => ({ data: { user }, error: null }) } } as unknown as SupabaseClient;
    await assert.rejects(validateSignupSession(client, "code"));
  }
});
