import test from "node:test";
import assert from "node:assert/strict";
import { ticketSources, ticketClickParameters, ticomboConfig, type AffiliateConfig } from "./ticket-sources.ts";
import { allowedParameters } from "./analytics.ts";

const official = { label: "Buy tickets", url: "https://club.example/tickets?fixture=123", source_label: "Club" };
const now = new Date("2026-11-28T12:00:00Z");
function config(): AffiliateConfig {
  // Synthetic reserved .example hosts, never legitimate Partnerize configuration.
  return { enabled: true, campaigns: { synthetic: { approved: true, region: "Europe",
    trackingOrigins: ["https://tracking.example"], eventOrigins: ["https://marketplace.example"] } },
  fixtures: { "123": { campaign: "synthetic", eventUrl: "https://marketplace.example/event/abc",
    trackingUrl: "https://tracking.example/approved-token", evidenceReference: "synthetic-local-test",
    validUntil: "2027-01-01T00:00:00Z" } } };
}
test("default affiliate configuration is disabled and empty", () => {
  assert.deepEqual(ticomboConfig, { enabled: false, campaigns: {}, fixtures: {} });
  assert.deepEqual(ticketSources(null, 123), []);
});
test("official destination and label remain exact with absent affiliate configuration", () => {
  const result = ticketSources(official, 123);
  assert.equal(result.length, 1); assert.equal(result[0].url, official.url); assert.equal(result[0].label, official.label);
  const approvedHttp = { ...official, url: "http://approved-club.example/tickets" };
  assert.equal(ticketSources(approvedHttp)[0].url, approvedHttp.url);
});
test("official first; exact approved fixture tracking destination second", () => {
  const result = ticketSources(official, 123, config(), now);
  assert.deepEqual(result.map(s => s.source), ["official", "ticombo"]);
  assert.equal(result[1].url, config().fixtures["123"].trackingUrl);
});
test("disabled provider and unapproved campaign never render", () => {
  const c = config(); c.enabled = false; assert.equal(ticketSources(official, 123, c, now).length, 1);
  c.enabled = true; c.campaigns.synthetic.approved = false;
  assert.deepEqual(ticketSources(null, 123, c, now), []);
});
test("missing destination, fixture, campaign or review evidence fails closed", () => {
  for (const field of ["eventUrl", "trackingUrl", "campaign", "evidenceReference"] as const) {
    const c = config(); c.fixtures["123"][field] = "";
    assert.deepEqual(ticketSources(null, 123, c, now), []);
  }
  assert.deepEqual(ticketSources(null, 124, config(), now), []);
  assert.deepEqual(ticketSources(null, undefined, config(), now), []);
});
test("malformed, non-HTTPS, homepage, credential and unapproved URLs rejected", () => {
  for (const url of ["javascript:alert(1)", "http://tracking.example/event", "https://evil.example/event",
    "https://tracking.example.evil.example/event", "https://user:secret@tracking.example/event",
    "https://tracking.example/", "https://tracking.example/event#fragment", "https://tracking.example\\evil/event",
    "https://tracking.example/event\n", "not a URL"]) {
    const c = config(); c.fixtures["123"].trackingUrl = url;
    assert.deepEqual(ticketSources(null, 123, c, now), [], url);
  }
});
test("event destination independently validated; tracking approval alone is insufficient", () => {
  const c = config(); c.fixtures["123"].eventUrl = "https://marketplace.example/";
  assert.deepEqual(ticketSources(null, 123, c, now), []);
  c.fixtures["123"].eventUrl = "https://different.example/event/abc";
  assert.deepEqual(ticketSources(null, 123, c, now), []);
});
test("expired or invalid review validity cannot release partner links", () => {
  for (const date of ["", "invalid", now.toISOString(), "2026-11-01T00:00:00Z"]) {
    const c = config(); c.fixtures["123"].validUntil = date;
    assert.deepEqual(ticketSources(null, 123, c, now), []);
  }
});
test("Ticombo-only future state requires no official source or account", () => {
  const result = ticketSources(null, 123, config(), now);
  assert.equal(result.length, 1); assert.equal(result[0].source, "ticombo");
  assert.equal(result[0].description, "Ticket marketplace · Partner link");
});
test("existing click event classifies source and strips URLs, IDs and tracking fields", () => {
  for (const source of ticketSources(official, 123, config(), now)) {
    const params = ticketClickParameters(source);
    assert.equal(params.source, source.source);
    assert.deepEqual(allowedParameters("ticket_click", { ...params, url: source.url, fixture_id: 123,
      publisher_id: "secret", campaign: "synthetic" }), params);
  }
  assert.deepEqual(allowedParameters("ticket_selector_opened", { surface: "fixture", url: official.url }), { surface: "fixture" });
});
