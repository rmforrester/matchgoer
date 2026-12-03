"use client";
import {useEffect,useState} from "react";
import Link from "next/link";
import api from "@/lib/api";
import {useGuestPlans} from "./useGuestPlans";
import {guestMatchdaysRoute,guestPlansDurable,removeGuestPlan,retainGuestPlan} from "@/lib/guest-plans";
import {fixtureStatusGroup} from "@/lib/fixture-status";
import {partitionMatchdays} from "@/lib/matchdays";
import MatchdayCard from "./MatchdayCard";
import {MatchdayIntentionButton,MatchdayRemoveButton} from "./MatchdayPlanButtons";
import AccountAuthChoices from "./AccountAuthChoices";
type SavedFixture={fixture_id:number;fixture_date:string;home_team:string;away_team:string;league_name?:string;venue_id:number|null;venue_name:string|null;venue_city:string|null;status:string;going?:boolean};
export default function GuestMatchdays(){
 const all=useGuestPlans();const plans=all.filter(p=>!p.owner);const signature=plans.map(p=>p.fixtureId).sort((a,b)=>a-b).join(":");
 const [fixtures,setFixtures]=useState<SavedFixture[]>([]);const [loading,setLoading]=useState(true);const [retry,setRetry]=useState(0);const [now,setNow]=useState(()=>new Date());
 useEffect(()=>{
  const controller=new AbortController();const ids=signature?signature.split(":").map(Number):[];
  const run=async()=>{const results=await Promise.allSettled(ids.map(async id=>{const r=await api.get(`/fixtures/${id}/social`,{signal:controller.signal});if(r.data.fixture?.fixture_id!==id)throw new Error("Fixture unavailable");return r.data.fixture as SavedFixture;}));if(!controller.signal.aborted){setFixtures(results.flatMap(r=>r.status==="fulfilled"?[r.value]:[]));setLoading(false);setNow(new Date());}};
  void run();return()=>controller.abort();
 },[signature,retry]);
 useEffect(()=>{const refresh=()=>setRetry(v=>v+1);window.addEventListener("focus",refresh);return()=>window.removeEventListener("focus",refresh);},[]);
 const saved=fixtures.filter(f=>plans.some(p=>p.fixtureId===f.fixture_id)).map(f=>({...f,going:plans.find(p=>p.fixtureId===f.fixture_id)?.status==="going"}));
 const upcoming=saved.filter(f=>["upcoming","postponed"].includes(fixtureStatusGroup(f.status))&&new Date(f.fixture_date)>now);
 const grouped=partitionMatchdays(upcoming,new Set<number>(),now);const other=saved.filter(f=>!upcoming.some(u=>u.fixture_id===f.fixture_id));const missing=plans.filter(p=>!saved.some(f=>f.fixture_id===p.fixtureId));
 const card=(f:SavedFixture)=><MatchdayCard key={f.fixture_id} fixture={f} venueName={f.venue_name} venueCity={f.venue_city} state="upcoming" badge={<span className="inline-block border border-[var(--brand-interactive)] px-2 py-1 text-xs font-extrabold uppercase text-[var(--brand-interactive)]">{f.going?"✓ Going":"☆ Interested"}</span>} footer={<div><div className="grid grid-cols-2 gap-2"><MatchdayIntentionButton selected={!f.going} onClick={()=>retainGuestPlan("interested",`/fixture/${f.fixture_id}`)}>{!f.going&&<span aria-hidden="true" className="mr-1">{"\u2713"}</span>}Interested</MatchdayIntentionButton><MatchdayIntentionButton selected={!!f.going} onClick={()=>retainGuestPlan("going",`/fixture/${f.fixture_id}`)}>{f.going&&<span aria-hidden="true" className="mr-1">{"\u2713"}</span>}Going</MatchdayIntentionButton></div><MatchdayRemoveButton onClick={()=>removeGuestPlan(f.fixture_id)}/></div>}/>;
 return <main className="mx-auto max-w-6xl px-4 py-6 sm:px-6"><h1 className="tt-display text-4xl sm:text-5xl">YOUR MATCHDAYS</h1><p className="mt-2 text-[var(--tt-muted)]">Your upcoming football.</p>
 {loading&&plans.length>0&&<p role="status" className="mt-4">Loading your saved matchdays…</p>}
 {plans.length===0?<section className="tt-panel mt-6 p-5"><p className="font-bold">Your next matchday starts here.</p><p className="mt-2">Find a match and choose Interested or Going. It will be kept on this device.</p><Link href="/" className="tt-action mt-4 inline-flex min-h-11 items-center px-4">DISCOVER FOOTBALL</Link></section>:<>
 <section aria-labelledby="guest-going" className="mt-6"><h2 id="guest-going" className="tt-display text-3xl text-[var(--brand-interactive)]">GOING</h2><div className="mt-3 grid gap-4 sm:grid-cols-2">{grouped.going.map(card)}</div>{!loading&&!grouped.going.length&&<p className="mt-2 text-sm text-[var(--tt-muted)]">No upcoming Going fixtures yet.</p>}</section>
 <section aria-labelledby="guest-interested" className="mt-6"><h2 id="guest-interested" className="tt-display text-3xl text-[var(--brand-interactive)]">INTERESTED</h2><div className="mt-3 grid gap-4 sm:grid-cols-2">{grouped.interested.map(card)}</div>{!loading&&!grouped.interested.length&&<p className="mt-2 text-sm text-[var(--tt-muted)]">No upcoming Interested fixtures yet.</p>}</section>
 {other.length>0&&<details className="mt-6"><summary className="min-h-11 cursor-pointer content-center font-bold">No longer upcoming ({other.length})</summary><p className="my-2 text-sm">Your saved choices are retained. Recording attendance requires an account.</p><div className="grid gap-4 sm:grid-cols-2">{other.map(card)}</div></details>}
 {!loading&&missing.length>0&&<section role="status" className="tt-panel mt-5 p-4"><p>Some fixture details are unavailable. Your choices are still on this device.</p>{missing.map(p=><div key={p.fixtureId} className="mt-3"><Link href={p.returnTo} className="min-h-11 content-center underline">Saved fixture {p.fixtureId}</Link><MatchdayRemoveButton onClick={()=>removeGuestPlan(p.fixtureId)}/></div>)}<button className="min-h-11 font-bold underline" onClick={()=>setRetry(v=>v+1)}>Retry details</button></section>}
 </>}
 {all.some(p=>p.owner)&&<p role="status" className="mt-4 text-sm">Some device choices are waiting for the account they were already linked to. Sign back into that account to retry them.</p>}
 <section className="mt-8 border-t border-[var(--tt-rule)] pt-5" aria-labelledby="keep-football"><h2 id="keep-football" className="tt-display text-2xl text-[var(--brand-interactive)]">KEEP YOUR FOOTBALL WITH YOU</h2><p className="mt-2 text-[var(--tt-muted)]">{guestPlansDurable()?"Your matchdays are saved on this device. Create a free account to keep them wherever football takes you.":"Your choices are kept for this visit. Device storage is unavailable; create an account to keep them after closing the app."}</p><AccountAuthChoices returnTo={guestMatchdaysRoute}/></section>
 </main>;
}
