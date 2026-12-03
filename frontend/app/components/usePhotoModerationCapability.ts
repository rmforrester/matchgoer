"use client";
import {useEffect,useState} from "react";
import api from "@/lib/api";
import {useAuth} from "./AuthProvider";
import {MODERATION_CHANGED} from "./ModeratorAttentionDot";
export function usePhotoModerationCapability() {
 const {authenticated,loading,accountKey}=useAuth();
 const [state,setState]=useState<{owner:string;allowed:boolean;pendingCount:number|null}>({owner:"",allowed:false,pendingCount:null});
 useEffect(()=>{if(!authenticated||loading)return; let active=true;let generation=0; const controller=new AbortController(); const update=async()=>{const request=++generation;try{const response=await api.get("/terraces/moderator/photos",{params:{limit:1},signal:controller.signal});if(active&&request===generation)setState({owner:accountKey,allowed:true,pendingCount:Number.isSafeInteger(response.data.pending_count)?Math.max(0,response.data.pending_count):null});}catch(error){if(active&&request===generation){const status=(error as {response?:{status?:number}}).response?.status;setState(current=>({owner:accountKey,allowed:status===401||status===403||status===404?false:current.owner===accountKey&&current.allowed,pendingCount:null}));}}}; const visible=()=>{if(document.visibilityState!=="hidden")void update();};void update();window.addEventListener(MODERATION_CHANGED,visible);window.addEventListener("focus",visible);document.addEventListener("visibilitychange",visible);return()=>{active=false;controller.abort();window.removeEventListener(MODERATION_CHANGED,visible);window.removeEventListener("focus",visible);document.removeEventListener("visibilitychange",visible);};},[authenticated,loading,accountKey]);
 return {allowed:authenticated&&!loading&&state.owner===accountKey&&state.allowed,pendingCount:state.owner===accountKey?state.pendingCount:null};
}
