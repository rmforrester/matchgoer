import {retainGuestPlan} from "./guest-plans.ts";
export type GateKind = "interested" | "going" | "ground" | "review" | "mate" | "board";
export const accountGateEvent = "matchgoer-account-gate";
export function requestAccountGate(kind: GateKind, returnTo?: string) {
  if (typeof window !== "undefined") {
    const destination=returnTo ?? window.location.pathname + window.location.search;
    retainGuestPlan(kind,destination);
    window.dispatchEvent(new CustomEvent(accountGateEvent, { detail: { kind, returnTo: destination } }));
  }
}
export function personalWriteKind(method: string | undefined, path: string | undefined): GateKind | null {
  if (!["post", "put", "patch", "delete"].includes((method ?? "get").toLowerCase())) return null;
  if (/^\/fixtures\/\d+\/interested(?:\?|$)/.test(path ?? "")) return "interested";
  if (/^\/fixtures\/\d+\/going(?:\?|$)/.test(path ?? "")) return "going";
  if (/^\/fixtures\/\d+\/attendance|^\/venues\/\d+\/(visits|collection)/.test(path ?? "")) return "ground";
  if (/^\/tips(?:\/|$)|away-day-reviews|\/board\/|\/board$|open-to-meet/.test(path ?? "")) return "review";
  return null;
}
export const guestEngagementKey = "matchgoer.guest-engagement.v1";
/** Suppress the optional nudge if its once-only state cannot be persisted. */
export function recordGuestFixtureView(target: Pick<Storage,"getItem"|"setItem"> | null, fixtureId?: number) {
  if (!target) return false;
  try {
    const value = JSON.parse(target.getItem(guestEngagementKey) ?? "null");
    const state = value && Number.isSafeInteger(value.views) && value.views >= 0 && typeof value.shown === "boolean" ? value : { views: 0, shown: false };
    const ids: number[] = Array.isArray(state.fixtureIds) ? state.fixtureIds.filter((id:unknown):id is number=>Number.isSafeInteger(id)&&Number(id)>0).slice(0,3) : [];
    if (fixtureId !== undefined && (!Number.isSafeInteger(fixtureId) || fixtureId <= 0 || ids.includes(fixtureId))) return false;
    const show = !state.shown && state.views + 1 >= 3;
    target.setItem(guestEngagementKey, JSON.stringify({ views: Math.min(state.views + 1, 3), shown: state.shown || show, ...(fixtureId === undefined ? {} : {fixtureIds: [...ids, fixtureId].slice(0,3)}) }));
    return show;
  } catch { return false; /* Never nag when the once-only choice cannot be stored. */ }
}
export const gateCopy = {
 interested: ["SAVE THIS MATCHDAY", "Create a free Matchgoer account to save matches you're interested in and keep them with you."],
 going: ["PLAN YOUR MATCHDAY", "Create a free Matchgoer account to add this match to your Matchdays."],
 ground: ["RECORD THIS GROUND", "Create a free Matchgoer account to record the grounds you've visited and build your football passport."],
 review: ["SHARE YOUR MATCHDAY", "Create a free Matchgoer account to share your matchday tips and ground reviews."],
 mate: ["WHO'S GOING?", "Create a free account to connect with other supporters going to this match."],
 board: ["JOIN THE MATCH BOARD", "Create a free account to join the conversation for this match."],
} as const;

/** Bounded UI-link handoff: telemetry can never strand account navigation. */
export async function continueAfterTelemetry(navigate: () => void, flush: () => Promise<unknown>, timeoutMs = 120) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  try {
    await Promise.race([Promise.resolve().then(flush).catch(() => undefined), new Promise<void>(resolve => { timer = setTimeout(resolve, timeoutMs); })]);
  } finally { clearTimeout(timer); navigate(); }
}
