import assert from "node:assert/strict";
import test from "node:test";
import {readFile} from "node:fs/promises";
import {execFileSync} from "node:child_process";
import {createRequire} from "node:module";
import {dirname,resolve} from "node:path";
import {fileURLToPath} from "node:url";
import {build,transform} from "esbuild";
const here=dirname(fileURLToPath(import.meta.url));
const require=createRequire(resolve(here,"../frontend/package.json"));
const React=require("react"),{renderToStaticMarkup}=require("react-dom/server");

async function compilePrivacy(source) {
  const result=await build({stdin:{contents:source,loader:"tsx",resolveDir:resolve(here,"../frontend/app/privacy")},bundle:true,write:false,format:"cjs",platform:"node",jsx:"automatic",external:["react","react/jsx-runtime"],plugins:[{name:"privacy-boundary-fixtures",setup(b){
    b.onResolve({filter:/^next\/link$/},()=>({path:"link",namespace:"fixtures"}));
    b.onResolve({filter:/(?:^|\/)AccountDeletion$/},()=>({path:"deletion",namespace:"fixtures"}));
    b.onLoad({filter:/.*/,namespace:"fixtures"},a=>({contents:a.path==="link"?'import React from "react";export default function Link(p){return React.createElement("a",p)}':'export function GuestDeletionAndReceipt(){return null}'}));
  }}]});
  const compiled={exports:{}};
  new Function("require","module","exports",result.outputFiles[0].text)(require,compiled,compiled.exports);
  return compiled.exports;
}
test("web privacy page renders identically to frozen build14",async()=>{
  const old=execFileSync("git",["show","29d5da7eae441202355f878f54efd4e1285db340:frontend/app/privacy/page.tsx"],{cwd:here,encoding:"utf8"});
  const current=await readFile(resolve(here,"../frontend/app/privacy/page.tsx"),"utf8");
  const baseline=await compilePrivacy(old),updated=await compilePrivacy(current);
  assert.equal(renderToStaticMarkup(React.createElement(updated.default)),renderToStaticMarkup(React.createElement(baseline.default)));
  const content=await compilePrivacy(await readFile(resolve(here,"../frontend/app/components/PrivacyContent.tsx"),"utf8"));
  const native=renderToStaticMarkup(React.createElement(content.default,{nativeAnalytics:true}));
  assert.ok(native.includes("app-instance identifier"));assert.ok(native.includes("resets local SDK analytics data"));
  assert.ok(!native.includes("Google Analytics 4 is disabled in the iPhone app"));
});
test("all shared analytics imports resolve to one native adapter; web transport is absent",async()=>{
  const meta=JSON.parse(await readFile(resolve(here,"bundle-meta.json"),"utf8"));
  const relevant=Object.entries(meta.inputs).filter(([name])=>name.startsWith("../frontend/")||name==="main.tsx");
  let redirected=0;
  for(const [name,entry]of relevant)for(const imported of entry.imports){
    if(/(?:^|\/)analytics(?:\.ts)?$/.test(imported.original??"")){
      assert.equal(imported.path,"native-analytics.ts",name);redirected++;
    }
  }
  assert.ok(redirected>=8);
  const bundle=await readFile(resolve(here,"dist/bundle.js"),"utf8");
  assert.ok(!bundle.includes("dataLayer"));assert.ok(!bundle.includes("target.gtag"));
  assert.ok(bundle.includes('function Script() {\n  return null;\n}'));
  assert.ok(bundle.includes("MatchgoerAnalytics"));
});
test("legacy analytics privacy boundaries remain intact with device consent status",async()=>{
  const old=execFileSync("git",["show","29d5da7eae441202355f878f54efd4e1285db340:frontend/lib/analytics.ts"],{cwd:here,encoding:"utf8"});
  // The approved next-build consent helpers intentionally change file bytes.
  // Keep the original privacy contract executable rather than freezing old UI.
  const compiled=await transform(old.replace("const schema =","export const schema ="),{loader:"ts",format:"cjs"});
  const module={exports:{}};new Function("module","exports",compiled.code)(module,module.exports);
  const baseline=module.exports,current=await import("../frontend/lib/analytics.ts");
  for(const path of ["/","/fixture/42?email=private","/venue/7#secret","/account","/auth/callback?code=secret","/privacy","/my-football","/my-stadiums","https://elsewhere.test"])
    assert.equal(current.safePage(path),baseline.safePage(path),path);
  for(const [event,rules]of Object.entries(baseline.schema)){
    for(const [key,values]of Object.entries(rules))for(const value of values)
      assert.deepEqual(current.allowedParameters(event,{[key]:value,email:"private",user_id:42,latitude:51,fixture_id:7}),{[key]:value});
    assert.deepEqual(current.allowedParameters(event,{email:"private",user_id:42,latitude:51,fixture_id:7}),{});
  }
  assert.equal(current.allowedParameters("unknown_event",{}),null);
});
