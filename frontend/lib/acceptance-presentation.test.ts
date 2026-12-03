import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
const read=(path:string)=>readFileSync(new URL(path,import.meta.url),"utf8");
test('signed-out Account retains three existing choices and removes only redundant links',()=>{
 const text=read('../app/account/page.tsx');
 assert.match(text,/<AccountAuthChoices returnTo="\/account"\s*\/>/);
 assert.doesNotMatch(text,/showSignIn|KEEP EXPLORING/);
 for(const route of ['/account/profile','/account/photos','/account/moderation','/account/analytics','/privacy','/account/safety'])assert.ok(text.includes(route));
 const signup=read('../app/signup/SignupForm.tsx');assert.match(signup,/accountRoute\("\/signin", returnTo\)/);
});
test('nudge reuses provider choices, keeps dismissal and yields to the existing modal',()=>{
 const text=read('../app/components/GuestExperience.tsx');
 const nudge=text.slice(text.indexOf('export function GuestFixtureNudge'),text.indexOf('export function GuestPersonalPage'));
 assert.match(nudge,/<AccountAuthChoices/);assert.match(nudge,/KEEP EXPLORING/);
 assert.match(nudge,/if\(!open\|\|authenticated\)return null/);
 assert.match(nudge,/recordGuestFixtureView\(store, fixtureId\)/);
 assert.ok(nudge.includes('[body:has(dialog[open])_&]:hidden'));
 assert.doesNotMatch(nudge,/<dialog|signInWithOAuth|signInWithIdToken/);
});
