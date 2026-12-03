import assert from "node:assert/strict";
import test from "node:test";
import { createNativeAnalytics, type AnalyticsBridge, type NativeState } from "./native-analytics-core.ts";
import { schema, type Consent, type AudienceClass } from "../frontend/lib/analytics.ts";

function harness() {
  let choice: Consent | null = null, path = "/", failing = false, ready = 0;
  const states: NativeState[] = [], events: Parameters<AnalyticsBridge["logEvent"]>[0][] = [];
  const bridge: AnalyticsBridge = {
    async setState(s) { states.push(s); if (failing) throw new Error("unavailable"); return { enabled: s.consent === "accepted" && s.audience !== null && s.pageAllowed, consent: s.consent }; },
    async logEvent(e) { if (failing) throw new Error("unavailable"); events.push(e); return { recorded: true }; },
  };
  const analytics = createNativeAnalytics(bridge, { consent: () => choice, path: () => path, ready: () => { ready++; }, timeoutMs: 30 });
  return { analytics, states, events, bridge, ready: () => ready, consent: (c: Consent | null) => { choice = c; },
    path: (p: string) => { path = p; }, fail: (f: boolean) => { failing = f; },
    async start(audience: AudienceClass = "unclassified") {
      choice = "accepted"; analytics.setAnalyticsAudience(audience); analytics.setAnalyticsEnabled(true); analytics.configureAnalytics(); await analytics.flush();
    } };
}

test("no consent: no enabled state or events even when a caller requests analytics", async () => {
  const h = harness(); h.analytics.setAnalyticsAudience("unclassified"); h.analytics.setAnalyticsEnabled(true); h.analytics.configureAnalytics();
  await h.analytics.flush(); assert.equal(h.events.length, 0); assert.ok(h.states.every(s => s.consent !== "accepted"));
  assert.equal(h.analytics.trackEvent("location_search", { search_method: "map" }), false);
});
test("rejected consent stays disabled", async () => {
  const h = harness(); h.consent("rejected"); h.analytics.setAnalyticsAudience("external"); h.analytics.setAnalyticsEnabled(true); h.analytics.configureAnalytics();
  await h.analytics.flush(); assert.equal(h.events.length, 0);
});
for (const audience of ["internal", "external", "unclassified"] as const) test(`${audience} collects only after consent and classification`, async () => {
  const h = harness(); await h.start(audience);
  assert.equal(h.states.at(-1)?.audience, audience); assert.equal(h.events.filter(e => e.name === "page_view").length, 1);
  assert.equal(h.analytics.trackEvent("location_search", { search_method: "location", result_count_bucket: "1-10" }), true);
  await h.analytics.flush(); assert.equal(h.events.at(-1)?.name, "location_search");
});
test("consenting anonymous visitors need no registration", async () => {
  const h = harness(); await h.start(); assert.equal(h.states.at(-1)?.audience, "unclassified"); assert.ok(h.ready() > 0);
});
test("explicit acceptance works for this runtime when localStorage cannot persist", async () => {
  const h = harness(); h.analytics.acceptAnalytics(); h.analytics.setAnalyticsAudience("unclassified"); h.analytics.setAnalyticsEnabled(true); h.analytics.configureAnalytics();
  await h.analytics.flush(); assert.equal(h.states.at(-1)?.explicitConsent, true); assert.equal(h.events.length, 1);
});
test("audience pending or invalid pauses without classifying as an external user", async () => {
  const h = harness(); await h.start(); const before = h.events.length;
  h.analytics.setAnalyticsAudience(null); assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }), false);
  h.analytics.setAnalyticsAudience("private@example.test" as never); await h.analytics.flush(); assert.equal(h.events.length, before);
});
test("withdrawal is immediate, cancels queued events and stays disabled with stale accepted storage", async () => {
  const h = harness(); await h.start(); const before = h.events.length;
  h.analytics.trackEvent("fixture_saved", { surface: "fixture" }); h.analytics.withdrawAnalytics();
  h.analytics.setAnalyticsEnabled(true); h.analytics.configureAnalytics(); await h.analytics.flush();
  assert.equal(h.events.length, before); assert.equal(h.states.at(-1)?.consent, "rejected");
  assert.equal(h.analytics.trackEvent("ticket_click", { surface: "fixture" }), false);
  h.analytics.acceptAnalytics(); h.analytics.setAnalyticsEnabled(true); await h.analytics.flush();
  assert.equal(h.states.at(-1)?.explicitConsent, true); assert.equal(h.states.at(-1)?.consent, "accepted");
});
test("every existing allowed event keeps its name and enum parameters; attendance remains excluded", async () => {
  const h = harness(); await h.start();
  for (const [name, rules] of Object.entries(schema)) {
    const parameters = Object.fromEntries(Object.entries(rules).map(([k, v]) => [k, v[0]]));
    const sent = h.analytics.trackEvent(name as keyof typeof schema, parameters);
    assert.equal(sent, name !== "attendance_recorded");
    await h.analytics.flush(); if (sent) assert.deepEqual(h.events.at(-1)?.parameters, parameters);
  }
});
test("personal details, fixture identifiers, coordinates and caller-supplied audience are stripped", async () => {
  const h = harness(); await h.start("external");
  h.analytics.trackEvent("fixture_saved", { surface: "fixture", email: "private@example.test", latitude: 42, user_id: "secret", fixture_id: 123, audience_class: "internal" });
  await h.analytics.flush(); assert.deepEqual(h.events.at(-1)?.parameters, { surface: "fixture" });
  assert.equal(h.analytics.trackEvent("login_with_email" as never, {}), false);
});
test("page families are masked and page views and once-events deduplicate", async () => {
  const h = harness(); await h.start(); h.analytics.trackPage("/"); h.analytics.trackPage("/");
  h.path("/fixture/42"); h.analytics.trackPage("/fixture/42"); h.analytics.trackPage("/fixture/42");
  assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }, "loaded"), true);
  assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }, "loaded"), false);
  await h.analytics.flush(); assert.equal(h.events.filter(e => e.name === "page_view").length, 2);
  assert.equal(JSON.stringify(h.events).includes("/42"), false);
  h.path("/"); h.analytics.trackPage("/"); h.path("/fixture/42"); h.analytics.trackPage("/fixture/42");
  assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }, "loaded"), true);
});
test("private routes never produce explicit events", async () => {
  const h = harness(); await h.start(); h.path("/auth/callback?code=secret"); h.analytics.setAnalyticsEnabled(false); h.analytics.trackPage(h.states.length.toString());
  assert.equal(h.analytics.trackEvent("sign_up", { surface: "account" }), false); await h.analytics.flush();
  assert.equal(JSON.stringify(h.events).includes("secret"), false);
});
test("transport errors are contained and foreground retry recovers without duplicate page views", async () => {
  const h = harness(); h.fail(true); await h.start(); assert.equal(h.events.length, 0);
  h.fail(false); h.analytics.resume(); await h.analytics.flush(); assert.equal(h.events.length, 1);
  h.analytics.resume(); await h.analytics.flush(); assert.equal(h.events.length, 1);
  h.fail(true); assert.doesNotThrow(() => h.analytics.trackEvent("ticket_click", { surface: "fixture" })); await h.analytics.flush();
});
test("withdrawal does not wait behind a hung native event acknowledgement", async () => {
  const h = harness(); await h.start(); h.bridge.logEvent = () => new Promise(() => {});
  h.analytics.trackEvent("fixture_saved", { surface: "fixture" }); await new Promise(r => setTimeout(r, 0));
  h.analytics.withdrawAnalytics(); await new Promise(r => setTimeout(r, 0));
  assert.equal(h.states.at(-1)?.consent, "rejected"); await h.analytics.flush();
});
test("stale enable acknowledgements cannot revive collection after withdrawal", async () => {
  const h = harness(); let complete: ((v: { enabled: boolean }) => void) | undefined;
  h.bridge.setState = s => { h.states.push(s); return s.consent === "accepted" ? new Promise(r => { complete = r; }) : Promise.resolve({ enabled: false }); };
  h.consent("accepted"); h.analytics.setAnalyticsAudience("external"); h.analytics.setAnalyticsEnabled(true); h.analytics.configureAnalytics();
  await new Promise(r => setTimeout(r, 0)); h.analytics.withdrawAnalytics(); complete?.({ enabled: true }); await h.analytics.flush();
  assert.equal(h.events.length, 0); assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }), false);
});
test("registration is deferred to an allowed page and emitted once", async () => {
  const h = harness(); await h.start(); h.analytics.registrationCompleted(); h.path("/auth/callback"); h.analytics.trackPage("/auth/callback");
  h.path("/"); h.analytics.trackPage("/"); h.analytics.trackPage("/"); await h.analytics.flush();
  assert.equal(h.events.filter(e => e.name === "sign_up").length, 1);
});

test("Account preference reads acknowledged consent without an analytics event on Account", async () => {
  const h = harness(); h.path("/account"); h.consent("accepted"); h.analytics.setAnalyticsAudience("external");
  h.analytics.setAnalyticsEnabled(false); h.analytics.configureAnalytics(); await h.analytics.flush();
  assert.deepEqual(h.analytics.getAnalyticsConsent(), { choice: "accepted", ready: true });
  assert.equal(h.events.length, 0);
  h.analytics.withdrawAnalytics();
  assert.deepEqual(h.analytics.getAnalyticsConsent(), { choice: "rejected", ready: true });
  await h.analytics.flush(); assert.equal(h.events.length, 0);
});

test("native persisted rejection overrides a stale WebView acceptance in Account", async () => {
  const h = harness(); h.bridge.setState = async () => ({ enabled: false, consent: "rejected" });
  await h.start(); assert.deepEqual(h.analytics.getAnalyticsConsent(), { choice: "rejected", ready: true });
  assert.equal(h.analytics.trackEvent("fixture_view", { surface: "fixture" }), false);
});

test("unavailable native acknowledgement never reports consent ON", async () => {
  const h = harness(); h.fail(true); await h.start();
  assert.notEqual(h.analytics.getAnalyticsConsent().choice, "accepted");
  assert.equal(h.analytics.getAnalyticsConsent().ready, false);
});

test("uninitialised native policy cannot claim accepted WebView consent is confirmed", async () => {
  const h = harness(); h.bridge.setState = async () => ({ enabled: false, consent: "unknown" });
  await h.start(); assert.deepEqual(h.analytics.getAnalyticsConsent(), { choice: null, ready: false });
  assert.equal(h.events.length, 0);
});
