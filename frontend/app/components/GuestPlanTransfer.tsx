"use client";
import {useEffect,useRef,useState} from "react";
import {usePathname,useRouter} from "next/navigation";
import {useAuth} from "./AuthProvider";
import {useGuestPlans} from "./useGuestPlans";
import {claimGuestPlans,completeGuestPlans,guestTransferDestination,readPlans,type GuestPlan} from "@/lib/guest-plans";
import {getSupabaseBrowserClient} from "@/lib/supabase";
import {fixtureStatusGroup} from "@/lib/fixture-status";
import api from "@/lib/api";
import {notifyPersonalHistoryChanged} from "@/lib/personal-history";

export default function GuestPlanTransfer(){
 const {authenticated,loading,accountKey,issue,passwordRecovery}=useAuth();const router=useRouter();const pathname=usePathname();const plans=useGuestPlans();
 const [failure,setFailure]=useState<{owner:string;text:string}|null>(null);const [attempt,setAttempt]=useState(0);
 const tried=useRef(new Set<string>());
 const pending=plans.filter(p=>p.pending&&(!p.owner||p.owner===accountKey));
 const signature=pending.map(p=>p.revision).join(":");
 useEffect(()=>{
  if(!authenticated||loading||issue||passwordRecovery||!signature||pathname.startsWith("/auth/")||pathname==="/signup"||pathname==="/signin"||pathname==="/account/conflict")return;
  // Store updates during partial completion must not automatically retry failures.
  const ticket=`${accountKey}:${attempt}`;
  if(!signature.split(":").some(revision=>!tried.current.has(`${ticket}:${revision}`)))return;
  let active=true;const controller=new AbortController();
  const work=async()=>{
   const confirmed:GuestPlan[]=[];const retained:number[]=[];
   try{
    const batch=readPlans().filter(p=>p.pending&&(!p.owner||p.owner===accountKey)&&!tried.current.has(`${ticket}:${p.revision}`));
    const sessionForOwner=async()=>{
     const result=await getSupabaseBrowserClient()?.auth.getSession();const session=result?.data.session;
     if(!active||result?.error||!session?.access_token||session.user.id!==accountKey||session.user.is_anonymous)throw new Error("Session not ready");
     return {signal:controller.signal,headers:{Authorization:`Bearer ${session.access_token}`}};
    };
    await sessionForOwner();
    if(!claimGuestPlans(batch,accountKey))throw new Error("Device choices could not be safely claimed");
    const destination=batch[0]?guestTransferDestination(batch[0]):null;
    for(const plan of batch){
     if(!active)return;
     try{
      const config=await sessionForOwner();
      const {data}=await api.get(`/fixtures/${plan.fixtureId}/social`,config);
      if(!active)return;
      const f=data.fixture;
      if(f?.fixture_id!==plan.fixtureId||!(new Date(f.fixture_date).getTime()>Date.now())||!["upcoming","postponed"].includes(fixtureStatusGroup(f.status))||data.own_attendance?.attended)throw new Error("Fixture no longer eligible");
      if(data.interested===true){
       if(data.going!==(plan.status==="going"))throw new Error("Existing account choice retained");
       confirmed.push(plan);continue;
      }
      if(data.interested!==false)throw new Error("Account choice unavailable");
      // This guarded method is unsupported by older APIs (405/404), so even a
      // backend rollback cannot turn a create-only import into an ordinary toggle.
      const freshConfig=await sessionForOwner();
      const response=await api.post(`/fixtures/${plan.fixtureId}/going`,{going:plan.status==="going",create_only:true},freshConfig);
      if(!active)return;
      if(response.data.fixture_id!==plan.fixtureId||response.data.interested!==true||response.data.going!==(plan.status==="going"))throw new Error("Plan not confirmed");
      const check=await api.get(`/fixtures/${plan.fixtureId}/social`,await sessionForOwner());
      if(!active)return;
      if(check.data.fixture?.fixture_id!==plan.fixtureId||check.data.interested!==true||check.data.going!==(plan.status==="going")||check.data.own_attendance?.attended)throw new Error("Persistence not confirmed");
      confirmed.push(plan);
     }catch{if(!active)return;retained.push(plan.fixtureId);}
    }
    if(!active)return;
    for(const plan of readPlans().filter(p=>p.pending&&p.owner===accountKey))tried.current.add(`${ticket}:${plan.revision}`);
    setFailure(retained.length?{owner:accountKey,text:`${retained.length} device choice${retained.length===1?" is":"s are"} still waiting (${retained.join(", ")}). Existing account choices have been kept. Review them in Matchdays; retry after a temporary failure.`}:null);
    // One removal/notification/navigation after the complete batch, never mid-loop.
    if(confirmed.length){completeGuestPlans(confirmed,accountKey);notifyPersonalHistoryChanged();if(destination)router.replace(destination);}
   }catch{if(active){for(const plan of readPlans().filter(p=>p.pending&&p.owner===accountKey))tried.current.add(`${ticket}:${plan.revision}`);setFailure({owner:accountKey,text:"Your choices are still on this device. We couldn't safely keep them in your account yet."});}}
  };
  const timer=window.setTimeout(()=>void work(),0);
  return()=>{active=false;clearTimeout(timer);controller.abort();};
 },[authenticated,loading,accountKey,issue,passwordRecovery,signature,attempt,router,pathname]);
 return failure?.owner===accountKey&&authenticated&&pending.length>0?<aside role="status" className="tt-panel mx-4 my-3 p-4"><p>{failure.text}</p><button type="button" className="min-h-11 font-bold underline" onClick={()=>setAttempt(v=>v+1)}>Retry keeping my matchday</button></aside>:null;
}
