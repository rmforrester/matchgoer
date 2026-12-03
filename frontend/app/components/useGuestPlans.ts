"use client";
import {useMemo,useSyncExternalStore} from "react";
import {guestPlansChanged,parsePlans,planSnapshot} from "@/lib/guest-plans";
function subscribe(notify:()=>void){window.addEventListener(guestPlansChanged,notify);window.addEventListener("storage",notify);return()=>{window.removeEventListener(guestPlansChanged,notify);window.removeEventListener("storage",notify);};}
export function useGuestPlans(){const raw=useSyncExternalStore(subscribe,planSnapshot,()=>"[]");return useMemo(()=>parsePlans(raw),[raw]);}
