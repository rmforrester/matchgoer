"use client";
import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";
import AccountShell from "@/app/components/AccountShell";
import { useAuth } from "@/app/components/AuthProvider";
import PasswordUpdateForm from "@/app/components/PasswordUpdateForm";
import api from "@/lib/api";
import { signinRoute, userFacingAuthError } from "@/lib/auth-flow";

export default function ProfileScreen() {
  const { authenticated, loading, profile, email, refreshAccount } = useAuth();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  useEffect(() => { const timer = window.setTimeout(() => setName(profile?.display_name ?? ""), 0); return () => window.clearTimeout(timer); }, [profile?.display_name]);
  async function save(event: FormEvent) {
    event.preventDefault(); setError(""); setSaved("");
    const value = name.trim();
    if (!value && profile) { setName(profile.display_name); setSaved("Your current display name has been kept."); return; }
    if (value && (value.length < 2 || value.length > 40)) return setError("Use 2 to 40 characters for your display name.");
    setBusy(true);
    try {
      const response = await api.patch("/profile", value ? { display_name: value } : {});
      if (!response.data.display_name || (value && response.data.display_name !== value)) throw new Error("Name not confirmed");
      await refreshAccount(); setSaved("Display name saved.");
    } catch (requestError) { setError(userFacingAuthError(requestError, "We couldn't save your display name. Please try again.")); }
    finally { setBusy(false); }
  }
  return <AccountShell kicker="Your account" title="PROFILE" intro="Your name, email and password."><Link href="/account" className="block min-h-11 content-center font-bold underline">Back to Account</Link>
    {loading ? <p role="status">Checking your account…</p> : authenticated ? <>
        <p className="mt-3 break-all text-sm"><span className="font-bold">Email</span><br />{email || "Email unavailable"}</p>
        <form onSubmit={save} className="mt-4 grid gap-2"><label className="grid gap-1 text-sm font-bold">Display name<input maxLength={40} autoComplete="nickname" value={name} onChange={e => setName(e.target.value)} className="tt-control w-full min-w-0 px-3 font-normal" /><span className="font-normal text-[var(--tt-muted)]">Optional. Leave blank to keep your current name.</span></label>
          {error && <p role="alert" className="text-sm font-bold text-red-800">{error}</p>}{saved && <p role="status" className="text-sm font-bold text-[var(--brand-interactive)]">{saved}</p>}
          <button disabled={busy} className="tt-action px-4">{busy ? "Saving…" : "Save display name"}</button></form>
        <details className="mt-4 border-t border-[var(--tt-rule)] pt-2"><summary className="min-h-11 cursor-pointer list-none content-center font-bold focus-visible:outline-2 [&::-webkit-details-marker]:hidden">Change password</summary><PasswordUpdateForm /></details>
</> : <Link href={signinRoute("/account/profile")} className="tt-action mt-4 inline-flex items-center px-4">SIGN IN</Link>}
  </AccountShell>;
}
