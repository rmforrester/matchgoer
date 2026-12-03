"use client";
import Link from "next/link";
import {useState} from "react";
import AppleSignInButton from "./AppleSignInButton";
import GoogleSignInButton from "./GoogleSignInButton";
import {accountRoute,signinRoute} from "@/lib/auth-flow";
import {queueGuestPlans} from "@/lib/guest-plans";

/** Presentation only: the existing buttons own provider auth and its return flow. */
export default function AccountAuthChoices({returnTo,beforeStart,showSignIn=false}:{returnTo:string;beforeStart?:()=>void;showSignIn?:boolean}) {
 const [busy,setBusy]=useState(false);const [error,setError]=useState("");
 const prepare=()=>{beforeStart?.();queueGuestPlans(returnTo);};
 return <div className="mt-4 min-w-0">
  <AppleSignInButton returnTo={returnTo} disabled={busy} onBusyChange={setBusy} beforeStart={prepare} label="Continue with Apple" />
  <GoogleSignInButton returnTo={returnTo} disabled={busy} onBusyChange={setBusy} beforeStart={prepare} compact />
  <p className="my-3 text-center text-sm text-[var(--tt-muted)]">or</p>
  <Link href={accountRoute("/signup",returnTo)} aria-disabled={busy} onClick={event=>{if(busy){event.preventDefault();return;}try{prepare();setError("");}catch{event.preventDefault();setError("Your local choice changed. Return to the fixture to choose it again.");}}} className="tt-action inline-flex min-h-11 w-full items-center justify-center px-4 text-center">CONTINUE WITH EMAIL</Link>
  {showSignIn&&<Link href={signinRoute(returnTo)} aria-disabled={busy} onClick={event=>{if(busy)event.preventDefault();}} className="mt-2 block min-h-11 content-center text-center font-bold underline">SIGN IN</Link>}
  {error&&<p role="alert" className="mt-2 text-sm">{error}</p>}
 </div>;
}
