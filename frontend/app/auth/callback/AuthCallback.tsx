"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";

import AccountShell from "@/app/components/AccountShell";
import { useAuth } from "@/app/components/AuthProvider";
import { accountRoute, authCallbackRoute, completeAuthenticatedFlow, safeReturnTo, signinRoute, userFacingAuthError } from "@/lib/auth-flow";
import { clearSignupReturn, validateSignupSession } from "@/lib/email-verification";
import { googleCallbackError } from "@/lib/google-signin";
import { confirmationLinkError } from "@/lib/auth-reliability";
import { getSupabaseBrowserClient } from "@/lib/supabase";
import { clearConversionHandoffAfter, loadConversionHandoff } from "@/lib/account-conversion-checkpoint";

export default function AuthCallback({ code, returnTo: requestedReturnTo, handoffToken, providerError, google = false, emailSignup = false }: { code?: string; returnTo?: string; handoffToken?: string; providerError?: string; google?: boolean; emailSignup?: boolean }) {
  const router = useRouter();
  const { refreshAccount, isPasswordRecovery } = useAuth();
  // Capture provider failures before Supabase removes the URL fragment.
  const oauthError = useRef(google ? providerError ?? (typeof window !== "undefined" ? new URLSearchParams(window.location.hash.slice(1)).get("error") : null) : null);
  const [error, setError] = useState(google && providerError ? googleCallbackError(providerError) : providerError ? "This confirmation link is unavailable. It may have expired or already been used. Sign in if you confirmed your email, or request a new link." : "");
  const returnTo = safeReturnTo(requestedReturnTo);
  const signupAttempt = useRef<Promise<string> | null>(null);
  const [verifiedDestination, setVerifiedDestination] = useState<string | null>(null);
  // Routing hint only, never permission to update a password. Capture before
  // Supabase validates/removes the fragment; its recovery event can be deferred.
  const recoveryLink = useRef(typeof window !== "undefined" && new URLSearchParams(window.location.hash.slice(1)).get("type") === "recovery");

  useEffect(() => {
    if (providerError) return;
    if (oauthError.current) {
      const message = googleCallbackError(oauthError.current);
      const timer = window.setTimeout(() => setError(message), 0);
      return () => window.clearTimeout(timer);
    }
    const supabase = getSupabaseBrowserClient();
    if (!supabase) {
      window.setTimeout(() => setError("Account services are unavailable right now."), 0);
      return;
    }
    let cancelled = false;
    if (emailSignup) {
      // One code exchange/claim even when React replays effects. No browser code
      // or deep-link hint is accepted as proof without SDK/server validation.
      if (!signupAttempt.current) signupAttempt.current = (async () => {
        if (!code) throw new Error("Missing confirmation code");
        const session = await validateSignupSession(supabase, code);
        const checkpoint = loadConversionHandoff();
        const destination = await clearConversionHandoffAfter(completeAuthenticatedFlow(
          session, checkpoint?.returnTo ?? returnTo, handoffToken ?? checkpoint?.token));
        await refreshAccount();
        try { clearSignupReturn(); } catch { /* Cleanup cannot block an authenticated account. */ }
        return destination.route;
      })();
      void signupAttempt.current.then(route => {
        if (!cancelled) {
          window.history.replaceState(null, "", window.location.pathname);
          setVerifiedDestination(route);
        }
      }, requestError => {
        if (!cancelled) setError(confirmationLinkError(requestError)
          ? "This link has expired or already been used. Sign in if you confirmed your email, or request a fresh link."
          : userFacingAuthError(requestError, "We couldn't finish verification on this device. Sign in with your email and password, or request a fresh link. Your saved history remains unchanged."));
      });
      return () => { cancelled = true; };
    }
    void (async () => {
      try {
        // Let URL validation finish before deciding whether this is recovery.
        await supabase.auth.getSession();
        await new Promise(resolve => window.setTimeout(resolve, 0));
        if (cancelled) return;
        if (recoveryLink.current || isPasswordRecovery()) { router.replace(accountRoute("/auth/recovery", returnTo)); return; }
        if (code) {
          const { error: exchangeError } = await supabase.auth.exchangeCodeForSession(code);
          if (exchangeError) throw exchangeError;
        }
        const { data, error: sessionError } = await supabase.auth.getSession();
        if (sessionError) throw sessionError;
        if (cancelled) return;
        if (isPasswordRecovery()) { router.replace(accountRoute("/auth/recovery", returnTo)); return; }
        if (!data.session) throw new Error("Authentication did not create a session");
        const checkpoint = loadConversionHandoff();
        const conversionToken = handoffToken ?? checkpoint?.token;
        const destination = await clearConversionHandoffAfter(
          completeAuthenticatedFlow(data.session, checkpoint?.returnTo ?? returnTo, conversionToken),
        );
        await refreshAccount();
        if (!cancelled) router.replace(destination.route);
      } catch (requestError) {
        if (!cancelled) setError(google ? userFacingAuthError(requestError, googleCallbackError()) : confirmationLinkError(requestError) ? "This confirmation link has expired or already been used. Sign in if your email is confirmed, or request a new link." : userFacingAuthError(requestError, "We couldn't finish account setup. Sign in or request a new confirmation link. Your saved history remains unchanged."));
      }
    })();
    return () => { cancelled = true; };
  }, [code, emailSignup, google, handoffToken, isPasswordRecovery, providerError, refreshAccount, returnTo, router]);

  if (verifiedDestination) return <AccountShell kicker="Account setup" title="EMAIL VERIFIED" intro="Your Matchgoer account is ready.">
    <button type="button" onClick={() => router.replace(verifiedDestination)} className="tt-action mt-6 w-full px-4">Continue →</button>
  </AccountShell>;

  return <AccountShell kicker="Account setup" title={error ? "Setup paused" : "Saving your football"} intro={error || "Checking your sign-in and keeping your saved history with you."}>
    {error ? <div className="mt-6 grid gap-3"><a href={signinRoute(returnTo, handoffToken)} className="tt-action inline-flex items-center justify-center px-5">Sign in</a>{!google && <a href={accountRoute("/auth/confirm", returnTo)} className="tt-action tt-action-secondary inline-flex items-center justify-center px-5">Request a new confirmation link</a>}{!google && <a href={authCallbackRoute(returnTo, handoffToken)} className="min-h-11 content-center text-sm underline">Retry account setup</a>}</div> : <p role="status" className="mt-6 font-extrabold uppercase tracking-[0.08em] text-[var(--brand-interactive)]">Finishing account setup…</p>}
  </AccountShell>;
}
