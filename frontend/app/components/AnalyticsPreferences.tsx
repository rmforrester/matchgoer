"use client";
import { useEffect, useState } from "react";
import { analyticsChoiceEvent, analyticsStateEvent, getAnalyticsConsent, openAnalyticsPreferences, withdrawAnalytics, type AnalyticsConsentState } from "@/lib/analytics";

export function useAnalyticsConsent() {
  const [state, setState] = useState<AnalyticsConsentState>({ choice: null, ready: false });
  useEffect(() => {
    const update = () => setState(getAnalyticsConsent());
    const timer = window.setTimeout(update, 0);
    window.addEventListener(analyticsChoiceEvent, update); window.addEventListener(analyticsStateEvent, update); window.addEventListener("storage", update);
    return () => { window.clearTimeout(timer); window.removeEventListener(analyticsChoiceEvent, update); window.removeEventListener(analyticsStateEvent, update); window.removeEventListener("storage", update); };
  }, []);
  return state;
}

export default function AnalyticsPreferences() {
  const state = useAnalyticsConsent();
  if (!state.ready) return <p role="status" className="text-sm">Checking analytics preferences…</p>;
  const allowed = state.choice === "accepted";
  return <div><p className="text-sm font-bold">Analytics <strong>{allowed ? "ON" : "OFF"}</strong></p><p className="mt-2 text-sm">{allowed ? "You've allowed anonymous analytics to help improve Matchgoer." : "Analytics are disabled on this device."}</p><button type="button" onClick={() => { if (allowed) withdrawAnalytics(); else openAnalyticsPreferences(true); }} className="mt-2 block min-h-11 w-full text-left font-bold underline underline-offset-4 focus-visible:outline-2">{allowed ? "Withdraw analytics consent" : "Allow analytics"}</button></div>;
}
