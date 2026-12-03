"use client";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ReactNode } from "react";
import AccountShell from "@/app/components/AccountShell";
import { useAuth } from "@/app/components/AuthProvider";
import LogoutButton from "@/app/components/LogoutButton";
import { usePhotoModerationCapability } from "@/app/components/usePhotoModerationCapability";
import { useAnalyticsConsent } from "@/app/components/AnalyticsPreferences";
import AccountAuthChoices from "@/app/components/AccountAuthChoices";
function Row({href,children,value}:{href:string;children:ReactNode;value?:string}) { return <Link href={href} className="flex min-h-12 items-center justify-between gap-3 border-b border-[var(--tt-rule)] py-3 font-bold"><span className="min-w-0 break-words">{children}</span><span className="flex shrink-0 items-center gap-2 text-sm"><span>{value}</span><span aria-hidden="true">→</span></span></Link>; }
function Group({title,children}:{title:string;children:ReactNode}) { return <section className="mt-6"><h2 className="tt-display text-xl uppercase text-[var(--brand-interactive)]">{title}</h2>{children}</section>; }
export default function AccountPage() {
 const router=useRouter(); const {authenticated,loading,issue,refreshAccount,logoutError}=useAuth(); const consent=useAnalyticsConsent(); const moderation=usePhotoModerationCapability();
 return <AccountShell kicker="Your Matchgoer" title="ACCOUNT" intro={authenticated ? "Your matchdays. Your preferences." : "Keep your football with you."}>
 {issue && <div role="status" className="mt-3 text-sm"><p>{issue==="expired" ? "Your session has ended. Sign in again to continue." : issue==="unlinked" ? "Finish confirming your email and signing in to connect your account." : "Matchgoer is temporarily unavailable. Your saved history has not been discarded."}</p>{issue==="unavailable" && <button type="button" className="min-h-11 font-bold underline" onClick={()=>void refreshAccount()}>Try again</button>}</div>}
 {loading ? <p role="status" className="mt-4">Checking your account…</p> : authenticated ? <>
 <Group title="Your account"><Row href="/account/profile">Profile</Row><Row href="/account/photos">Your photos</Row></Group>
 <Group title="Preferences"><Row href="/account/analytics" value={!consent.ready ? "Checking…" : consent.choice==="accepted" ? "On" : "Off"}>Analytics</Row></Group>
 <Group title="Privacy & data"><Row href="/privacy">Privacy &amp; cookies</Row><Row href="mailto:privacy@matchgoer.com?subject=Matchgoer%20personal%20data%20request">Request your personal data</Row><Row href="/account/delete">Delete account</Row></Group>
 {moderation.allowed && <Group title="Admin"><Row href="/account/moderation" value={moderation.pendingCount===null ? "Checking…" : moderation.pendingCount===0 ? "All caught up" : `${moderation.pendingCount} pending`}>Photo moderation</Row></Group>}
 <Link href="/account/safety" className="mt-4 block min-h-11 content-center text-sm underline">Help, feedback &amp; blocked matchgoers</Link>
 <LogoutButton label="Sign out" className="mt-2 block min-h-11 text-left text-sm font-bold underline" onSuccess={()=>router.replace("/")} />
 </> : <>
 <Group title="Keep your matchdays"><p className="mt-1 text-sm">Save Interested and Going fixtures across devices.</p></Group><Group title="Build your ground history"><p className="mt-1 text-sm">Keep the grounds you&apos;ve visited.</p></Group><Group title="Contribute"><p className="mt-1 text-sm">Share photos and help other matchgoers.</p></Group>
 {issue!=="unavailable" && <AccountAuthChoices returnTo="/account" />}
 <div className="mt-3 text-sm"><Row href="/account/analytics" value={!consent.ready ? "Checking…" : consent.choice==="accepted" ? "On" : "Off"}>Analytics</Row><Row href="/privacy">Privacy &amp; cookies</Row><Row href="/account/safety">Help &amp; feedback</Row></div>
 </>}{logoutError && <p role="alert" className="mt-3 text-sm">{logoutError}</p>}
 </AccountShell>;
}
