"use client";
import {useEffect,useState} from "react";
import {usePathname,useRouter} from "next/navigation";
import {useAuth} from "./AuthProvider";
import {useGuestPlans} from "./useGuestPlans";
import {claimGuestPlan,completeGuestPlan,readPlans} from "@/lib/guest-plans";
import {getSupabaseBrowserClient} from "@/lib/supabase";
import api from "@/lib/api";
import {notifyPersonalHistoryChanged} from "@/lib/personal-history";

// One global handoff per account; backend writes are also idempotent.
const running=new Set<string>();
export default function GuestPlanTransfer(){
 const {authenticated,loading,accountKey,issue,passwordRecovery}=useAuth();const router=useRouter();const pathname=usePathname();const plans=useGuestPlans();
 const [failure,setFailure]=useState<{owner:string;text:string}|null>(null);const [attempt,setAttempt]=useState(0);
 const pending=plans.filter(p=>p.pending&&(!p.owner||p.owner===accountKey));
 const signature=pending.map(p=>p.revision).join(":");
 useEffect(()=>{
  // Existing auth owns its verification/claim screens. Transfer only after it returns.
  if(!authenticated||loading||issue||passwordRecovery||!signature||pathname.startsWith("/auth/")||pathname==="/signup"||pathname==="/signin"||pathname==="/account/conflict")return;
  let active=true;const controller=new AbortController();const lock=accountKey;
  const work=async()=>{
   if(running.has(lock))return;running.add(lock);
   try{
    for(const plan of readPlans().filter(p=>p.pending&&(!p.owner||p.owner===accountKey))){
     if(!active)return;
     const result=await getSupabaseBrowserClient()?.auth.getSession();const session=result?.data.session;
     if(!active)return;
     if(result?.error||!session?.access_token||session.user.id!==accountKey||session.user.is_anonymous)throw new Error("Session not ready");
     if(!claimGuestPlan(plan,accountKey))throw new Error("Intent could not be safely claimed");
     // Pin the verified account's token. An account switch cannot retarget this write.
     const config={signal:controller.signal,headers:{Authorization:`Bearer ${session.access_token}`}};
     const response=plan.status==="going"?await api.put(`/fixtures/${plan.fixtureId}/going`,{going:true},config):await api.post(`/fixtures/${plan.fixtureId}/interested`,undefined,config);
     if(!active)return;
     if(response.data.fixture_id!==plan.fixtureId||response.data.interested!==true||(plan.status==="going"&&response.data.going!==true))throw new Error("Plan not confirmed");
     completeGuestPlan(plan,accountKey);notifyPersonalHistoryChanged();router.replace(plan.returnTo);
    }
    if(active)setFailure(null);
   }catch{if(active)setFailure({owner:accountKey,text:"Your choice is still on this device. We couldn't keep it in your account yet."});}
   finally{running.delete(lock);}
  };
  // Let React's development remount finish before taking the per-account lock.
  const timer=window.setTimeout(()=>void work(),0);
  return()=>{active=false;clearTimeout(timer);controller.abort();};
 },[authenticated,loading,accountKey,issue,passwordRecovery,signature,attempt,router,pathname]);
 return failure?.owner===accountKey&&authenticated&&pending.length>0?<aside role="status" className="tt-panel mx-4 my-3 p-4"><p>{failure.text}</p><button type="button" className="min-h-11 font-bold underline" onClick={()=>setAttempt(v=>v+1)}>Retry keeping my matchday</button></aside>:null;
}
