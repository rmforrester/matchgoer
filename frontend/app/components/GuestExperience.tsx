"use client";
import GuestPlanTransfer from "./GuestPlanTransfer";
import { useGuestPlans } from "./useGuestPlans";
import {guestMatchdaysRoute,guestTransferDestination} from "@/lib/guest-plans";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "./AuthProvider";
import AccountAuthChoices from "./AccountAuthChoices";
import AccountConversionPrompt from "./AccountConversionPrompt";
import { accountGateEvent, recordGuestFixtureView, type GateKind } from "@/lib/guest-discovery";
import { accountRoute, signinRoute } from "@/lib/auth-flow";
import { trackEvent } from "@/lib/analytics";

export default function GuestExperience() {
 const { authenticated, loading } = useAuth(); const path=usePathname();const plans=useGuestPlans();const returning=plans.find(p=>p.pending&&!p.owner);
 const [gate,setGate]=useState<{kind:GateKind;returnTo:string;path:string}|null>(null);
 useEffect(()=>{const receive=(e:Event)=>{const d=(e as CustomEvent).detail;if(!loading&&!authenticated&&d?.kind)setGate({...d,path});};window.addEventListener(accountGateEvent,receive);return()=>window.removeEventListener(accountGateEvent,receive);},[authenticated,loading,path]);
 return <><GuestPlanTransfer/>{!authenticated&&returning&&(path==="/signup"||path==="/signin")&&<aside className="mx-auto max-w-xl px-4 pt-3 text-sm"><Link href={guestTransferDestination(returning)} className="inline-flex min-h-11 items-center font-bold underline">{guestTransferDestination(returning)===guestMatchdaysRoute?"Keep exploring \u2014 return to your matchdays":"Keep exploring \u2014 return to your fixture"}</Link><p>Your choice stays on this device while you sign in.</p></aside>}<AccountConversionPrompt open={!loading&&!authenticated&&gate!==null&&gate.path===path} kind={gate?.kind??"interested"} returnTo={gate?.returnTo} onDismiss={()=>setGate(null)}/></>;
}
export function GuestFixtureNudge({fixtureId}:{fixtureId:number}) {
 const {authenticated,loading}=useAuth();const [open,setOpen]=useState(false);const seen=useRef<number|null>(null);
 useEffect(()=>{if(authenticated||loading)return;const timer=window.setTimeout(()=>{if(seen.current===fixtureId)return;seen.current=fixtureId;let store:Storage|null=null;try{store=localStorage;}catch{}const show=recordGuestFixtureView(store, fixtureId);setOpen(show);if(show)trackEvent("signup_nudge_shown",{});},0);return()=>clearTimeout(timer);},[fixtureId,authenticated,loading]);
 if(!open||authenticated)return null;
 return <aside aria-label="Make Matchgoer yours" className="tt-panel my-5 p-5 [body:has(dialog[open])_&]:hidden"><h2 className="tt-display text-2xl">MAKE MATCHGOER YOURS</h2><p className="mt-2">Save matches, record the grounds you&apos;ve visited and build your football passport.</p><div className="mt-4 grid gap-2"><AccountAuthChoices returnTo={`/fixture/${fixtureId}`} beforeStart={()=>{trackEvent("signup_nudge_action",{action:"create_account"});trackEvent("signup_started",{source:"nudge"});}} /><button type="button" onClick={()=>{setOpen(false);trackEvent("signup_nudge_action",{action:"dismiss"});}} className="min-h-11 text-sm underline">KEEP EXPLORING</button></div></aside>;
}
export function GuestPersonalPage({ground=false}:{ground?:boolean}) {
 const destination=ground?"/my-football?tab=visited":"/my-football?tab=interested";
 return <main className="mx-auto max-w-xl px-4 py-8"><h1 className="tt-display text-4xl">{ground?"YOUR GROUNDS":"YOUR MATCHDAYS"}</h1><p className="mt-3">Keep your matchdays, grounds and football memories with you.</p><p className="mt-3 text-sm">Create a free account to keep your football across devices. You can keep exploring without one.</p><div className="mt-5 grid gap-2"><Link href={accountRoute("/signup",destination)} className="tt-action inline-flex items-center justify-center px-4">CREATE ACCOUNT</Link><Link href={signinRoute(destination,null,true)} className="tt-action tt-action-secondary inline-flex items-center justify-center px-4">SIGN IN</Link><Link href="/" className="min-h-11 content-center text-center underline">KEEP EXPLORING</Link></div></main>;
}
