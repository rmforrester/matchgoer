import test from "node:test";
import assert from "node:assert/strict";
import { recordGuestFixtureView, guestEngagementKey, personalWriteKind, gateCopy } from "./guest-discovery.ts";
function store() { const data=new Map<string,string>();return {getItem:(key:string)=>data.get(key)??null,setItem:(key:string,value:string)=>{data.set(key,value);}}; }
test("nudge shows on third loaded fixture view, is consumed immediately, and never repeats",()=>{const s=store();assert.equal(recordGuestFixtureView(s),false);assert.equal(recordGuestFixtureView(s),false);assert.equal(recordGuestFixtureView(s),true);for(let i=0;i<20;i++)assert.equal(recordGuestFixtureView(s),false);assert.deepEqual(JSON.parse(s.getItem(guestEngagementKey)!),{views:3,shown:true});});
test("stored dismissal/consumption survives a fresh caller",()=>{const s=store();s.setItem(guestEngagementKey,JSON.stringify({views:3,shown:true}));assert.equal(recordGuestFixtureView(s),false);});

test("third distinct fixture triggers once; repeated visits do not advance it",()=>{
 const s=store();
 for(const id of [10,10,11,10,11])assert.equal(recordGuestFixtureView(s,id),false);
 assert.equal(recordGuestFixtureView(s,12),true);
 for(const id of [10,12,13,14])assert.equal(recordGuestFixtureView(s,id),false);
});
test("legacy shown/dismissed state is never reset by the new presentation",()=>{
 const s=store();s.setItem(guestEngagementKey,JSON.stringify({views:3,shown:true}));
 for(const id of [1,2,3,4])assert.equal(recordGuestFixtureView(s,id),false);
});
test("legacy unfinished counts remain valid; blocked storage and invalid IDs do not prompt",()=>{
 const s=store();s.setItem(guestEngagementKey,JSON.stringify({views:2,shown:false}));
 assert.equal(recordGuestFixtureView(s,99),true);
 for(const id of [0,-1,NaN])assert.equal(recordGuestFixtureView(store(),id),false);
 assert.equal(recordGuestFixtureView(null,99),false);
});
test("personal writes are classified while discovery and auth/legacy transfer are unrestricted",()=>{for(const [path,kind]of[["/fixtures/1/interested","interested"],["/fixtures/1/going","going"],["/fixtures/1/attendance","ground"],["/venues/2/visits","ground"],["/venues/2/away-day-reviews","review"],["/tips","review"]])assert.equal(personalWriteKind("post",path),kind);for(const path of["/session","/account/claim","/account/conversion-handoff","/nearby","/venues/2/guide"])assert.equal(personalWriteKind("post",path),null);assert.equal(personalWriteKind("get","/fixtures/1/interested"),null);});
test("contextual copy distinguishes persistence intent and never claims a guest save succeeded",()=>{assert.equal(gateCopy.interested[0],"SAVE THIS MATCHDAY");assert.equal(gateCopy.going[0],"PLAN YOUR MATCHDAY");assert.equal(gateCopy.ground[0],"RECORD THIS GROUND");});

import { allowedParameters } from "./analytics.ts";
test("guest funnel context never accepts personal or fixture identifiers",()=>{assert.deepEqual(allowedParameters("account_gate_action",{gate_type:"interested",action:"create_account",email:"private@example.test",fixture_id:42,user_id:1}),{gate_type:"interested",action:"create_account"});assert.deepEqual(allowedParameters("fixture_view",{surface:"fixture",account_state:"guest",latitude:51.5}),{surface:"fixture",account_state:"guest"});});

test("automatic nudge is suppressed when local preferences cannot be persisted",()=>{const blocked={getItem:()=>null,setItem:()=>{throw new Error("storage blocked");}};for(let i=0;i<10;i++){assert.equal(recordGuestFixtureView(blocked),false);assert.equal(recordGuestFixtureView(null),false);}});

import { continueAfterTelemetry } from "./guest-discovery.ts";
test("account entry flushes once before navigating",async()=>{const calls:string[]=[];await continueAfterTelemetry(()=>{calls.push("navigate");},async()=>{calls.push("flush");});assert.deepEqual(calls,["flush","navigate"]);});
test("analytics failure never blocks account entry",async()=>{let navigated=0;await continueAfterTelemetry(()=>{navigated++;},async()=>{throw new Error("unavailable");});assert.equal(navigated,1);});
test("hung analytics is bounded and cannot strand account entry",async()=>{let navigated=0;await continueAfterTelemetry(()=>{navigated++;},()=>new Promise(()=>{}),5);assert.equal(navigated,1);});
