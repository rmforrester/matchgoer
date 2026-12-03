"use client";
import MapDirections from "./MapDirections";
import { poiDestinationUrls } from "../../lib/poi-destination";

export default function DestinationLink({ url, className, destinationName = "" }: { url: string | null; className?: string; destinationName?: string }) {
  const urls = poiDestinationUrls(url, destinationName);
  return urls ? <MapDirections urls={urls} name={destinationName} className={className} /> : null;
}
