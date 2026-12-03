// No SDK/network imports: the native transport is injected and failures stay local.
import { allowedParameters, safePage, type AnalyticsEvent, type AudienceClass, type Consent, type AnalyticsConsentState } from "../frontend/lib/analytics.ts";

export type NativeState = { generation: number; consent: Consent | "unknown"; explicitConsent: boolean; audience: AudienceClass | null; pageAllowed: boolean };
export interface AnalyticsBridge {
  setState(state: NativeState): Promise<{ enabled: boolean; consent?: Consent | "unknown" }>;
  logEvent(event: { generation: number; name: string; parameters: Record<string, string> }): Promise<{ recorded: boolean }>;
}
type Environment = {
  consent(): Consent | null;
  path(): string;
  ready(): void;
  consentChanged?(state: AnalyticsConsentState): void;
  timeoutMs?: number;
};

export function createNativeAnalytics(bridge: AnalyticsBridge, environment: Environment) {
  let audience: AudienceClass | null = null;
  let requested = false, acceptedHere = false, withdrawn = false, configured = false;
  let generation = 0, lastState = "", lastPage = "", navigation = "", pendingRegistration = false;
  let enabled = false;
  let consentState: AnalyticsConsentState = { choice: null, ready: false };
  function reportConsent(choice: Consent | null, ready: boolean) {
    consentState = { choice, ready }; environment.consentChanged?.(consentState);
  }
  const recorded = new Set<string>();
  // Serialise bridge calls; never retain events across a consent/audience change.
  let queue: Promise<unknown> = Promise.resolve();
  let stateReady: Promise<unknown> = Promise.resolve();
  async function bounded<T>(work: () => Promise<T>): Promise<T> {
    let timer: ReturnType<typeof setTimeout> | undefined;
    try {
      return await Promise.race([Promise.resolve().then(work), new Promise<never>((_, reject) => {
        timer = setTimeout(() => reject(new Error("Analytics bridge unavailable")), environment.timeoutMs ?? 3000);
      })]);
    } finally { clearTimeout(timer); }
  }
  const enqueue = (work: () => Promise<unknown>, version = generation) => {
    const ready = stateReady;
    const next = queue.then(() => ready).then(() => version === generation ? bounded(work) : undefined).catch(() => undefined);
    queue = next;
    return next;
  };
  const consent = (): Consent | "unknown" => withdrawn ? "rejected" : acceptedHere ? "accepted" : environment.consent() ?? "unknown";
  function synchronize() {
    const state = { consent: consent(), explicitConsent: acceptedHere, audience, pageAllowed: requested && Boolean(safePage(environment.path())) };
    const key = JSON.stringify(state);
    if (key === lastState) return;
    lastState = key; enabled = false; generation += 1;
    reportConsent(state.consent === "rejected" ? "rejected" : null, state.consent === "rejected");
    const version = generation;
    // Consent revocation must never wait behind an unresponsive event/SDK call.
    // Swift rejects stale generations if acknowledgements arrive out of order.
    stateReady = bounded(async () => {
      const result = await bridge.setState({ ...state, generation: version });
      if (version !== generation) return;
      const effective = result.consent ?? (result.enabled ? "accepted" : undefined);
      const confirmed = effective === "accepted" || effective === "rejected" || (effective === "unknown" && state.consent !== "accepted");
      reportConsent(effective === "accepted" || effective === "rejected" ? effective : null, confirmed);
      enabled = result.enabled && effective === "accepted" && configured && state.consent === "accepted" && state.audience !== null && state.pageAllowed;
      if (enabled) { trackPage(environment.path()); environment.ready(); }
    }).catch(() => undefined);
  }
  function setAnalyticsAudience(value: AudienceClass | null) {
    const next = value === "internal" || value === "external" || value === "unclassified" ? value : null;
    if (next !== audience) { audience = next; lastPage = ""; recorded.clear(); }
    synchronize();
  }
  function setAnalyticsEnabled(value: boolean) { requested = value; synchronize(); }
  function configureAnalytics() {
    if (configured) return;
    configured = true;
    // A pending setState acknowledgement will observe configured=true. Re-sync
    // when a previous acknowledgement completed before this call.
    lastState = ""; synchronize();
  }
  function acceptAnalytics() { acceptedHere = true; withdrawn = false; lastPage = ""; recorded.clear(); }
  function withdrawAnalytics() {
    withdrawn = true; acceptedHere = false; requested = false; enabled = false;
    pendingRegistration = false; lastPage = ""; recorded.clear(); synchronize();
  }
  function send(name: string, parameters: Record<string, string>) {
    const version = generation;
    void enqueue(async () => {
      if (!enabled) return;
      await bridge.logEvent({ generation: version, name, parameters });
    }, version);
  }
  function trackEvent(event: AnalyticsEvent, parameters: Record<string, unknown> = {}, once?: string) {
    if (!enabled || !safePage(environment.path()) || event === "attendance_recorded") return false;
    const safe = allowedParameters(event, parameters);
    if (!safe) return false;
    const path = environment.path();
    if (navigation !== path) { navigation = path; recorded.clear(); }
    const key = once ? `${path}:${event}:${once}` : null;
    if (key && recorded.has(key)) return false;
    if (key) recorded.add(key);
    send(event, safe as Record<string, string>);
    return true;
  }
  function trackPage(path: string) {
    if (navigation !== path) { navigation = path; recorded.clear(); }
    const page = safePage(path);
    if (!enabled || !page) { lastPage = ""; return; }
    if (lastPage !== path) {
      lastPage = path;
      // Keep the existing page_view event; do not also emit screen_view.
      send("page_view", { page_location: `capacitor://localhost${page}`, page_title: "Matchgoer" });
    }
    if (pendingRegistration) { pendingRegistration = false; trackEvent("sign_up", { surface: "account" }); }
  }
  return { setAnalyticsAudience, setAnalyticsEnabled, configureAnalytics, acceptAnalytics, withdrawAnalytics,
    getAnalyticsConsent: () => consentState,
    trackEvent, trackPage, resume: () => { lastState = ""; synchronize(); },
    registrationCompleted: () => { if (consent() === "accepted") pendingRegistration = true; },
    // Tests await the complete chain, including events enqueued by acknowledgements.
    flush: async () => { let previous, ready; do { previous = queue; ready = stateReady; await ready; await previous; } while (previous !== queue || ready !== stateReady); } };
}
