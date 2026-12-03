import { registerPlugin } from "@capacitor/core";
import { createNativeAnalytics, type AnalyticsBridge } from "./native-analytics-core.ts";
// This file deliberately imports the shared contract, not its web transport.
import { consentKey, readConsent, storeConsent, analyticsStateEvent } from "../frontend/lib/analytics.ts";
export { allowedParameters, analyticsChoiceEvent, analyticsPreferencesEvent, consentKey, measurementId,
  openAnalyticsPreferences, readConsent, storeConsent, analyticsStateEvent, resultBucket, safePage, safeReferrer } from "../frontend/lib/analytics.ts";
export type { AnalyticsEvent, AudienceClass, Consent, AnalyticsConsentState } from "../frontend/lib/analytics.ts";

const bridge = registerPlugin<AnalyticsBridge>("MatchgoerAnalytics");
const analytics = createNativeAnalytics(bridge, {
  consent: readConsent,
  path: () => typeof window === "undefined" ? "" : window.location.pathname,
  ready: () => window.dispatchEvent(new Event("matchgoer-analytics-ready")),
  consentChanged: state => {
    // Native persisted rejection remains authoritative over stale WebView storage.
    if (state.ready && state.choice && state.choice !== readConsent()) storeConsent(state.choice);
    window.dispatchEvent(new Event(analyticsStateEvent));
  },
});
if (typeof document !== "undefined") document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "visible") analytics.resume();
});
export const { setAnalyticsAudience, setAnalyticsEnabled, configureAnalytics, acceptAnalytics, trackEvent, trackPage, getAnalyticsConsent } = analytics;
export function withdrawAnalytics() {
  analytics.withdrawAnalytics();
  storeConsent("rejected");
  try { sessionStorage.removeItem("matchgoer.analytics-registration"); } catch { /* No telemetry. */ }
}
export function registrationStarted() {
  if (readConsent() === "accepted") try { sessionStorage.setItem("matchgoer.analytics-registration", "pending"); } catch { /* No telemetry. */ }
}
export function registrationCompleted() {
  try {
    if (sessionStorage.getItem("matchgoer.analytics-registration") === "pending" && readConsent() === "accepted") analytics.registrationCompleted();
    sessionStorage.removeItem("matchgoer.analytics-registration");
  } catch { /* No telemetry. */ }
}

// Flush the existing queue only; consent/generation guards remain authoritative.
export const flushAnalytics = analytics.flush;
