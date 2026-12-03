"use client";

import { guestPlansDurable, readPlans } from "@/lib/guest-plans";
import AccountEntryLink from "./AccountEntryLink";
import AccountAuthChoices from "./AccountAuthChoices";
import { useEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { trackEvent } from "@/lib/analytics";
import { gateCopy, type GateKind } from "@/lib/guest-discovery";
import { accountRoute, signinRoute } from "@/lib/auth-flow";

type Props = { open: boolean; kind: GateKind; onDismiss: () => void; returnTo?: string };

export default function AccountConversionPrompt({ open, kind, onDismiss, returnTo }: Props) {
  const pathname = usePathname();
  const dialog = useRef<HTMLDialogElement>(null);
  const reported = useRef(false);
  useEffect(() => { if (!open) { reported.current=false; return; } if (!reported.current) { reported.current=true; trackEvent("account_gate_shown", { gate_type: kind }); } }, [open, kind]);
  useEffect(() => {
    if (!open || !dialog.current) return;
    const element = dialog.current;
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const previousOverflow = document.body.style.overflow;
    element.showModal();
    document.body.style.overflow = "hidden";
    return () => {
      element.close();
      document.body.style.overflow = previousOverflow;
      if (opener?.isConnected) opener.focus({ preventScroll: true });
    };
  }, [open]);
  if (!open) return null;
  const plan = (kind === "interested" || kind === "going") && returnTo ? readPlans().find(p=>p.returnTo===returnTo) : undefined;
  const [title, body] = plan ? ["KEEP MY MATCHDAY", guestPlansDurable() ? "This fixture has been saved on this device for now. Create a free account to keep this matchday and access it anywhere." : "Kept for this visit. Device storage is unavailable, so this choice cannot survive closing the app. Sign in to keep your matchday."] : gateCopy[kind];
  const beforeAuth=()=>{if(!plan||!readPlans().some(p=>p.returnTo===plan.returnTo&&p.revision===plan.revision&&!p.owner))throw new Error("Local intent changed");};
  return (
    <dialog ref={dialog} aria-labelledby="account-prompt-title" onCancel={event => { event.preventDefault(); onDismiss(); }} onClose={() => { if (!dialog.current?.open) onDismiss(); }}
      className="tt-panel fixed m-auto w-[calc(100%-2rem)] overflow-y-auto border-l-[8px] border-l-[var(--brand-interactive)] p-5 text-[var(--tt-ink)] backdrop:bg-black/60"
      style={{ inset: "env(safe-area-inset-top, 0px) env(safe-area-inset-right, 0px) env(safe-area-inset-bottom, 0px) env(safe-area-inset-left, 0px)", maxHeight: "calc(100dvh - env(safe-area-inset-top, 0px) - env(safe-area-inset-bottom, 0px) - 2rem)", maxWidth: "min(32rem, calc(100vw - env(safe-area-inset-left, 0px) - env(safe-area-inset-right, 0px) - 2rem))" }}>
      {plan&&<div className="relative -mx-5 -mt-5 mb-5"><div role="img" aria-label="Football at Meadowbank Stadium" className="h-28 bg-cover bg-center sm:h-36" style={{backgroundImage:"url('/brand/matchday-stadium.jpg')",backgroundPosition:"center bottom"}}/><span aria-label={`${plan.status === "going" ? "Going" : "Interested"} saved`} className="absolute -bottom-4 left-5 grid h-10 w-10 place-items-center border-2 border-[var(--tt-paper)] bg-[var(--brand-interactive)] text-2xl font-bold text-white">✓</span></div>}
      <h2 id="account-prompt-title" className="tt-display text-2xl">{title}</h2>
      <p className="mt-2 text-[var(--tt-muted)]">{body}</p>
      <div className="mt-4 grid gap-2">
        {plan ? <AccountAuthChoices returnTo={plan.returnTo} beforeStart={beforeAuth} /> : <AccountEntryLink href={accountRoute("/signup", returnTo ?? pathname)} onEntry={() => { trackEvent("account_gate_action", { gate_type: kind, action: "create_account" }); trackEvent("signup_started", { source: "gate" }); }} className="tt-action inline-flex min-h-11 items-center justify-center px-4 text-center">CREATE ACCOUNT</AccountEntryLink>}
        {!plan && <AccountEntryLink href={signinRoute(returnTo ?? pathname, null, true)} onEntry={() => trackEvent("account_gate_action", { gate_type: kind, action: "sign_in" })} className="tt-action tt-action-secondary inline-flex min-h-11 items-center justify-center px-4">SIGN IN</AccountEntryLink>}
        <button type="button" onClick={() => { trackEvent("account_gate_action", { gate_type: kind, action: "dismiss" }); onDismiss(); }} className="min-h-11 px-4 text-sm text-[var(--tt-muted)] underline underline-offset-4">{plan ? "KEEP EXPLORING" : "NOT NOW"}</button>
      </div>
    </dialog>
  );
}
