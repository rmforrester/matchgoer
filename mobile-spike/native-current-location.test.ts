import test from "node:test";
import assert from "node:assert/strict";
import { requestNativeLocation } from "./native-current-location-core.ts";
const position = { coords: { latitude: 51.5, longitude: -0.12, accuracy: 1000 }, timestamp: 1000 };
const options = { timeout: 10000, maximumAge: 60000 };
test("native result preserves coordinates including reduced precision and existing options", async () => {
 let received: unknown; let input: unknown;
 requestNativeLocation({ getCurrentPosition: async value => { input=value; return position; } }, value => { received=value; }, () => assert.fail("unexpected failure"), options);
 await Promise.resolve();assert.deepEqual(input,options);assert.deepEqual(received,position);
});
for (const [native,expected] of [["PERMISSION_DENIED",1],["POSITION_UNAVAILABLE",2],["TIMEOUT",3],["UNIMPLEMENTED",2]] as const) {
 test(`native ${native} uses existing Discover error ${expected} without browser fallback`, async () => {
  let code: number | undefined;
  requestNativeLocation({ getCurrentPosition: async () => { throw {code:native}; } }, () => assert.fail("no coordinates on failure"), value => { code=value.code; }, options);
  await Promise.resolve();assert.equal(code,expected);
 });
}
test("a subsequent native request still succeeds after denial or timeout", async () => {
 let count=0;const bridge={getCurrentPosition:async()=>{ if(++count===1)throw{code:"PERMISSION_DENIED"};return position; }};let result;
 requestNativeLocation(bridge,()=>assert.fail(),()=>{},options);await Promise.resolve();
 requestNativeLocation(bridge,p=>{result=p;},()=>assert.fail(),options);await Promise.resolve();assert.deepEqual(result,position);
});
