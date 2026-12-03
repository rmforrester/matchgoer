import { safeReturnTo } from "./auth-flow.ts";
import { parsePendingWhosGoingAction, type PendingWhosGoingAction } from "./pending-auth-action.ts";
import { anonymousApi } from "./api.ts";

const HANDOFF_KEY = "matchgoer.account-conversion.v1";
const PENDING_ACTION_KEY = "matchgoer.pending-auth-action.v1";

export type BrowserStorage = Pick<Storage, "getItem" | "setItem" | "removeItem">;

export type StoredHandoff = { token: string; expiresAt: string; returnTo: string };

function storage(): BrowserStorage | null {
  return typeof window === "undefined" ? null : window.localStorage;
}

export function saveConversionHandoff(value: StoredHandoff, target = storage()) {
  target?.setItem(HANDOFF_KEY, JSON.stringify(value));
}

export function loadConversionHandoff(now = Date.now(), target = storage()): StoredHandoff | null {
  if (!target) return null;
  try {
    const value = JSON.parse(target.getItem(HANDOFF_KEY) ?? "null") as Partial<StoredHandoff> | null;
    if (!value || typeof value.token !== "string" || value.token.length < 32 || typeof value.expiresAt !== "string" || typeof value.returnTo !== "string") throw new Error("invalid handoff");
    if (!Number.isFinite(Date.parse(value.expiresAt)) || Date.parse(value.expiresAt) <= now) throw new Error("expired handoff");
    return value as StoredHandoff;
  } catch {
    target.removeItem(HANDOFF_KEY);
    return null;
  }
}

export function clearConversionHandoff(target = storage()) {
  target?.removeItem(HANDOFF_KEY);
}

export async function prepareConversionHandoff(returnTo: string, target = storage()): Promise<StoredHandoff | null> {
  // Reuse the existing no-handoff claim path for a new device-only guest.
  // Existing legacy cookie owners still receive the same verified handoff.
  const session = (await anonymousApi.get("/session", { params: { create: false } })).data;
  if (session.user_id == null) {
    if (session.anonymous !== true || session.anonymous_activity !== false) throw new Error("Guest session not confirmed");
    clearConversionHandoff(target);
    return null;
  }
  const response = await anonymousApi.post("/account/conversion-handoff");
  const handoff = {
    token: String(response.data.handoff_token),
    expiresAt: String(response.data.expires_at),
    returnTo,
  };
  saveConversionHandoff(handoff, target);
  return handoff;
}

export async function prepareSigninConversion(
  returnTo: string,
  convertAnonymous: boolean,
  handoffToken?: string | null,
  target = storage(),
  dependencies: {
    getAnonymousSession?: () => Promise<{ anonymous: boolean; anonymous_activity: boolean }>;
    issueHandoff?: (returnTo: string, target: BrowserStorage | null) => Promise<StoredHandoff | null>;
  } = {},
) {
  let checkpoint = loadConversionHandoff(Date.now(), target);
  // Native navigation intent belongs to this sign-in attempt, not an older
  // transfer checkpoint. Keep its credential and expiry unchanged; the server
  // still validates ownership, expiry and one-time transfer.
  if (process.env.NEXT_PUBLIC_NATIVE_AUTH === "true" && checkpoint) {
    checkpoint = { ...checkpoint, returnTo: safeReturnTo(returnTo) };
    saveConversionHandoff(checkpoint, target);
  }
  if (handoffToken) return checkpoint;

  // A conversion explicitly initiated from an anonymous product action must be
  // bound to the current anonymous cookie. An older, otherwise valid local
  // checkpoint may belong to a consumed or replaced browser session.
  if (!convertAnonymous && checkpoint) return checkpoint;

  const session = dependencies.getAnonymousSession
    ? await dependencies.getAnonymousSession()
    : (await anonymousApi.get("/session", { params: { create: false } })).data;
  if (convertAnonymous || (session.anonymous && session.anonymous_activity)) {
    checkpoint = dependencies.issueHandoff
      ? await dependencies.issueHandoff(returnTo, target)
      : await prepareConversionHandoff(returnTo, target);
  }
  return checkpoint;
}

export async function clearConversionHandoffAfter<T>(operation: Promise<T>, target = storage()) {
  const result = await operation;
  clearConversionHandoff(target);
  return result;
}

export function savePendingWhosGoingFromReturnTo(returnTo: string, now = Date.now(), target = storage()) {
  if (!target) return null;
  const url = new URL(returnTo, "https://matchgoer.invalid");
  const fixtureId = Number(url.pathname.match(/^\/fixture\/(\d+)$/)?.[1]);
  const pending = parsePendingWhosGoingAction(url.searchParams, fixtureId, now);
  if (!pending) return null;
  target.setItem(PENDING_ACTION_KEY, JSON.stringify(pending));
  return pending;
}

export function loadPendingWhosGoing(expectedFixtureId: number, now = Date.now(), target = storage()): PendingWhosGoingAction | null {
  if (!target) return null;
  try {
    const value = JSON.parse(target.getItem(PENDING_ACTION_KEY) ?? "null") as Partial<PendingWhosGoingAction> | null;
    if (!value) return null;
    const params = new URLSearchParams({
      pendingAction: String(value.action ?? ""),
      pendingFixtureId: String(value.fixtureId ?? ""),
      pendingIssuedAt: String(value.issuedAt ?? ""),
    });
    const pending = parsePendingWhosGoingAction(params, expectedFixtureId, now);
    if (!pending) throw new Error("invalid pending action");
    return pending;
  } catch {
    target.removeItem(PENDING_ACTION_KEY);
    return null;
  }
}

export function clearPendingWhosGoing(target = storage()) {
  target?.removeItem(PENDING_ACTION_KEY);
}

type SocialConfirmation = { interested: boolean; open_to_meet: boolean };

export async function applyPendingWhosGoing(
  pending: PendingWhosGoingAction,
  put: (fixtureId: number) => Promise<SocialConfirmation>,
  read: () => Promise<SocialConfirmation>,
) {
  const updated = await put(pending.fixtureId);
  if (!updated.interested || !updated.open_to_meet) throw new Error("Pending action was not confirmed");
  const authoritative = await read();
  if (!authoritative.interested || !authoritative.open_to_meet) throw new Error("Authoritative social state did not confirm the pending action");
  return authoritative;
}
