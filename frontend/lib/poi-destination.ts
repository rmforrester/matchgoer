import type { MapPlatform } from "./map-destination.ts";
const normalise = (value: string) => value.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase().replace(/&/g, " and ").replace(/['’]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
/** Named searches are not verified pins. Never infer a business from street-only
 * text, unproven coordinate pairs or another provider's place identifier. */
export function poiDestinationUrls(value: string | null, name: string): Partial<Record<MapPlatform, string>> | null {
  if (!value || !name.trim()) return null;
  try {
    const source = new URL(value);
    if (source.protocol !== "https:" || source.username || source.password || source.port) return null;
    const google = ["google.com", "www.google.com", "maps.google.com"].includes(source.hostname) && /^\/maps\/(search|dir)\/?$/.test(source.pathname);
    const apple = source.hostname === "maps.apple.com" && ["/place", "/search"].includes(source.pathname);
    if (!google && !apple) return null;
    let query = (source.searchParams.get("query") || source.searchParams.get("destination") || source.searchParams.get("address") || "").trim();
    const place = source.searchParams.get(google ? "query_place_id" : "place-id") || (google ? source.searchParams.get("destination_place_id") : null);
    const tokens = normalise(name).split(" ").filter(t => t !== "the");
    const parts = query.split(",").filter(p => p.trim());
    const postcode = /\b[A-Z]{1,2}\d[A-Z\d]?\s*\d[A-Z]{2}\b/i.test(query);
    const addressed = parts.length >= 2 && (postcode || parts.length >= 3 && /\b(?:road|street|lane|avenue|way|stadium|park|ground|hall|terrace|place|crescent|parade|drive|square|quay|court|close)\b/i.test(query));
    // Existing content can bind an exact numbered address to a separate name.
    // Keep that binding explicit rather than opening an address-only result.
    if (addressed && /^\d+[a-z]?(?:[-–]\d+)?\s+/i.test(query)) query = `${name.trim()}, ${query}`;
    const text = ` ${normalise(query)} `;
    const named = tokens.length > 0 && tokens.every(t => text.includes(` ${t} `));
    const result: Partial<Record<MapPlatform, string>> = {};
    if (named && addressed && query.length <= 1000) {
      result.apple = `https://maps.apple.com/search?${new URLSearchParams({ query })}`;
      result.google = `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query })}`;
    }
    if (place && /^[A-Za-z0-9_-]{3,256}$/.test(place) && query.length <= 1000) {
      if (google && query) result.google = `https://www.google.com/maps/search/?${new URLSearchParams({ api: "1", query, query_place_id: place })}`;
      if (apple) result.apple = `https://maps.apple.com/place?${new URLSearchParams({ "place-id": place })}`;
    }
    return result.apple || result.google ? result : null;
  } catch { return null; }
}
