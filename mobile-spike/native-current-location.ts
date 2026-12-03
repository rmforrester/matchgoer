import { Capacitor, registerPlugin } from "@capacitor/core";
import type { LocationSuccess, LocationError } from "../frontend/lib/current-location";
import { requestNativeLocation, type LocationBridge } from "./native-current-location-core";
const location = registerPlugin<LocationBridge>("MatchgoerLocation");
export function locationAvailable() { return Capacitor.isNativePlatform() && Capacitor.isPluginAvailable("MatchgoerLocation"); }
export function getCurrentLocation(success: LocationSuccess, error: LocationError, options: PositionOptions) {
  requestNativeLocation(location, success, error, options);
}
