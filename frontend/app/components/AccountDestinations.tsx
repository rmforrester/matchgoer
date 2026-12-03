"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import AccountShell from "./AccountShell";
import { useAuth } from "./AuthProvider";
import AnalyticsPreferences from "./AnalyticsPreferences";
import OwnPhotoSubmissions from "./OwnPhotoSubmissions";
import AccountDeletion, { BlockedMatchgoers } from "./AccountDeletion";
import TerraceModeration from "./TerraceModeration";
import { signinRoute } from "@/lib/auth-flow";
function Screen({title,intro,children}:{title:string;intro:string;children:ReactNode}) { return <AccountShell kicker="Your account" title={title} intro={intro}><Link href="/account" className="mb-3 block min-h-11 content-center font-bold underline">Back to Account</Link>{children}</AccountShell>; }
export function AnalyticsScreen() { return <Screen title="ANALYTICS" intro="Your choice, on this device."><AnalyticsPreferences /></Screen>; }
export function PhotosScreen() { const {authenticated,loading}=useAuth(); return <Screen title="YOUR PHOTOS" intro="Your contributions and their review status.">{loading ? <p role="status">Checking your account…</p> : authenticated ? <OwnPhotoSubmissions /> : <Link className="tt-action inline-flex items-center px-4" href={signinRoute("/account/photos")}>SIGN IN</Link>}</Screen>; }
export function DeleteScreen() { const {authenticated,accountKey,loading}=useAuth(); return <Screen title="DELETE ACCOUNT" intro="Review the existing account-deletion options.">{loading ? <p role="status">Checking your account…</p> : authenticated ? <div key={accountKey}><AccountDeletion /></div> : <Link href={signinRoute("/account/delete")} className="min-h-11 underline">Sign in</Link>}</Screen>; }
export function SafetyScreen() { const {authenticated,accountKey}=useAuth(); return <Screen title="HELP & SAFETY" intro="Support and the people you have blocked."><Link href="/support" className="block min-h-11 content-center font-bold underline">Support and community guidelines</Link><a className="block min-h-11 content-center underline" href="mailto:hello@matchgoer.com?subject=Matchgoer%20feedback%20or%20problem">Send feedback or report a problem</a>{authenticated && <div key={accountKey}><BlockedMatchgoers /></div>}</Screen>; }
export function ModerationScreen() { return <Screen title="PHOTO MODERATION" intro="Review the pending photo queue."><TerraceModeration pendingOnly /><Link href="/account/submissions" className="mt-5 block min-h-11 content-center underline">Other submission tools</Link></Screen>; }
