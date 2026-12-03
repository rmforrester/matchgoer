"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";

import AppleSignInButton from "@/app/components/AppleSignInButton";
import GoogleSignInButton from "@/app/components/GoogleSignInButton";
import AccountShell from "@/app/components/AccountShell";
import { useAuth } from "@/app/components/AuthProvider";
import { accountRoute, completeAuthenticatedFlow, safeReturnTo, userFacingAuthError } from "@/lib/auth-flow";
import { getSupabaseBrowserClient } from "@/lib/supabase";
import { clearConversionHandoffAfter, loadConversionHandoff, prepareSigninConversion } from "@/lib/account-conversion-checkpoint";

export default function SigninForm({ returnTo: requestedReturnTo, handoffToken, convertAnonymous = false }: { returnTo?: string; handoffToken?: string; convertAnonymous?: boolean }) {
  const router = useRouter();
  const { refreshAccount, finishPasswordRecovery } = useAuth();
  const returnTo = safeReturnTo(requestedReturnTo);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    const supabase = getSupabaseBrowserClient();
    if (!supabase) return setError("Account services are unavailable right now.");
    setSaving(true); setError("");
    try {
      let checkpoint = await prepareSigninConversion(returnTo, convertAnonymous, handoffToken);
      const { data, error: signinError } = await supabase.auth.signInWithPassword({ email: email.trim(), password });
      if (signinError) throw signinError;
      if (!data.session) throw new Error("No provider session was created");
      finishPasswordRecovery();
      checkpoint = loadConversionHandoff() ?? checkpoint;
      const destination = await clearConversionHandoffAfter(
        completeAuthenticatedFlow(data.session, checkpoint?.returnTo ?? returnTo, handoffToken ?? checkpoint?.token),
      );
      await refreshAccount();
      router.replace(destination.route);
      router.refresh();
    } catch (requestError) {
      setError(userFacingAuthError(requestError, "We couldn't sign you in. Try again."));
    } finally { setSaving(false); }
  }

  return <AccountShell kicker="Account access" title="Sign in" intro="Pick up your saved matchdays, grounds and football history.">
    <AppleSignInButton label="Continue with Apple" returnTo={returnTo} disabled={saving} onBusyChange={setSaving} handoffToken={handoffToken} convertAnonymous={convertAnonymous} />
    <GoogleSignInButton compact returnTo={returnTo} disabled={saving} onBusyChange={setSaving} handoffToken={handoffToken} convertAnonymous={convertAnonymous} />
    <p className="mt-4 text-center text-sm text-[var(--tt-muted)]">or continue with email</p>
    <form onSubmit={submit} className="mt-6 grid gap-4">
      <label className="grid gap-1 text-sm font-extrabold uppercase tracking-[0.06em]">Email<input required type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} className="tt-control px-3 font-normal normal-case tracking-normal" /></label>
      <label className="grid gap-1 text-sm font-extrabold uppercase tracking-[0.06em]">Password<input required type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} className="tt-control px-3 font-normal normal-case tracking-normal" /></label>
      {error && <p role="alert" className="text-sm font-bold text-red-800">{error}</p>}
      <button disabled={saving} className="tt-action px-5">{saving ? "Signing in…" : "Sign in"}</button>
    </form>
    <div className="mt-4 grid gap-1 text-sm"><Link href={accountRoute("/auth/forgot-password", returnTo)} className="min-h-11 content-center font-bold underline">Forgot password?</Link><Link href={accountRoute("/auth/confirm", returnTo)} className="min-h-11 content-center underline">Need a new confirmation email?</Link></div>
    <p className="mt-6 border-t border-[var(--tt-rule)] pt-4 text-sm">New to Matchgoer? <Link className="font-extrabold uppercase text-[var(--brand-interactive)] underline decoration-2 underline-offset-4" href={accountRoute("/signup", returnTo)}>Create a free account →</Link></p>
    {process.env.NEXT_PUBLIC_NATIVE_AUTH === "true" && <div className="mt-4 flex flex-wrap gap-x-5 text-sm"><Link href="/privacy" className="inline-flex min-h-11 items-center underline">Privacy and data</Link><Link href="/support" className="inline-flex min-h-11 items-center underline">Support</Link></div>}
  </AccountShell>;
}
