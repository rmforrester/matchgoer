import test from "node:test";
import assert from "node:assert/strict";
import { poiDestinationUrls } from "./poi-destination.ts";
import { coordinatePlaceUrl } from "./map-destination.ts";
const source = (query: string) => `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query })}`;
test("Compleat Angler uses a named business search on both providers, never an address pin", () => {
  const query = "The Compleat Angler, 120 Prince of Wales Road, Norwich NR1 1NS";
  const urls = poiDestinationUrls(source(query), "Compleat Angler")!;
  for (const href of [urls.apple!, urls.google!]) {
    const url = new URL(href); assert.equal(url.searchParams.get("query"), query);assert.equal(url.searchParams.has("address"), false);
  }
  assert.equal(new URL(urls.apple!).pathname, "/search");
});
test("England, Scotland, Wales and Northern Ireland business destinations retain their locality", () => {
 for (const [name, query] of [["Compleat Angler", "The Compleat Angler, Prince of Wales Road, Norwich"], ["Hibernian Supporters Club", "Hibernian Supporters Club, 11 Sunnyside, Edinburgh EH7 5RA"], ["The Cornwall", "The Cornwall, 92 Cornwall Street, Cardiff CF11 6SR"], ["Cliftonville Social Club", "Cliftonville Social Club, Solitude, Cliftonville Street, Belfast"]]) assert.ok(poiDestinationUrls(source(query), name)?.apple);
});
test("multiple pubs on one street remain distinct; separately bound names are retained", () => {
 const a=poiDestinationUrls(source("10 Example Road, Norwich NR1 1NS"), "First Pub")!;
 const b=poiDestinationUrls(source("12 Example Road, Norwich NR1 1NS"), "Second Pub")!;
 assert.notEqual(a.apple,b.apple);assert.match(new URL(a.apple!).searchParams.get("query")!,/^First Pub,/);
});
test("ambiguous, street-only, missing and coordinate-only destinations are not navigable", () => {
 for (const q of ["", "The Crown", "The Crown, London", "The Crown, London, England", "Station Road, Norwich", "52.62811,1.305391", "0,0", "91,181", "A Different Pub, Example Road, Norwich"]) assert.equal(poiDestinationUrls(source(q),"The Crown"),null,q);
 assert.equal(poiDestinationUrls(null,"Pub"),null);
});
test("place identifiers remain provider-specific and unsupported destinations fail closed", () => {
 const urls=poiDestinationUrls(source("Pub")+"&query_place_id=ChIJverified123","Pub")!;
 assert.ok(urls.google);assert.equal(urls.apple,undefined);
 const apple=poiDestinationUrls("https://maps.apple.com/place?place-id=I521E602783BA9605","Pub")!;
 assert.ok(apple.apple);assert.equal(apple.google,undefined);
 for(const u of ["javascript:alert(1)","https://evil.test/maps/search/?query=Pub","https://user:pass@google.com/maps/search/?query=Pub"])assert.equal(poiDestinationUrls(u,"Pub"),null);
});
test("existing stadium coordinate destinations are unchanged", () => {
 assert.equal(new URL(coordinatePlaceUrl(52.622,1.309,"Carrow Road","apple")!).searchParams.get("coordinate"),"52.622,1.309");
 assert.equal(new URL(coordinatePlaceUrl(52.622,1.309,"Carrow Road","google")!).searchParams.get("query"),"52.622,1.309");
});
