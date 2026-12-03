/** Local device intent only. This module never calls an API or creates an identity. */
export type GuestPlan = {fixtureId:number;status:"interested"|"going";returnTo:string;revision:string;pending:boolean;owner:string|null};
export const guestPlansKey="matchgoer.guest-plans.v1";
export const guestPlansChanged="matchgoer-guest-plans-changed";
let memory="[]";
let volatile=false;
export function guestPlansDurable(){return !volatile;}
export function planSnapshot():string {
 if(typeof window==="undefined")return "[]";
 if(volatile)return memory;
 try{return localStorage.getItem(guestPlansKey)??"[]";}catch{return memory;}
}
export function parsePlans(raw:string):GuestPlan[] {
 try { const list:unknown=JSON.parse(raw);if(!Array.isArray(list)||list.length>50)return [];return list.filter((p):p is GuestPlan=>!!p&&Number.isSafeInteger(p.fixtureId)&&p.fixtureId>0&&(p.status==="interested"||p.status==="going")&&p.returnTo===`/fixture/${p.fixtureId}`&&typeof p.revision==="string"&&p.revision.length<100&&typeof p.pending==="boolean"&&(p.owner===null||typeof p.owner==="string"&&p.owner.length<100)); }catch{return [];}
}
export function readPlans(){return parsePlans(planSnapshot());}
function writePlans(plans:GuestPlan[]){memory=JSON.stringify(plans);try{localStorage.setItem(guestPlansKey,memory);volatile=false;}catch{volatile=true;}window.dispatchEvent(new Event(guestPlansChanged));return !volatile;}
export function retainGuestPlan(kind:string,returnTo:string) {
 const match=returnTo.match(/^\/fixture\/(\d+)$/); if(!match||(kind!=="interested"&&kind!=="going"))return;
 const fixtureId=Number(match[1]);if(!Number.isSafeInteger(fixtureId)||fixtureId<=0)return;
 const plans=readPlans();const existing=plans.find(p=>p.fixtureId===fixtureId);
 // Never hand an in-flight account-owned intent to a different account.
 if(existing?.owner)return;
 writePlans([...plans.filter(p=>p.fixtureId!==fixtureId).slice(-49),{fixtureId,status:kind,returnTo,revision:crypto.randomUUID(),pending:false,owner:null}]);
}
export function queueGuestPlan(returnTo:string) {writePlans(readPlans().map(p=>p.returnTo===returnTo&&!p.owner?{...p,pending:true}:p));}
export function claimGuestPlan(plan:GuestPlan,owner:string):boolean {
 const current=readPlans().find(p=>p.fixtureId===plan.fixtureId&&p.revision===plan.revision);
 if(!current?.pending||(current.owner&&current.owner!==owner))return false;
 return writePlans(readPlans().map(p=>p.fixtureId===plan.fixtureId&&p.revision===plan.revision?{...p,owner}:p));
}
export function completeGuestPlan(plan:GuestPlan,owner:string) {
 writePlans(readPlans().filter(p=>!(p.fixtureId===plan.fixtureId&&p.revision===plan.revision&&p.owner===owner)));
}
