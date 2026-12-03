import type { LocationPosition, LocationSuccess, LocationError } from "../frontend/lib/current-location.ts";
export type LocationBridge = { getCurrentPosition(options: PositionOptions): Promise<LocationPosition> };
/** No WebView fallback: a failed native request must never create a second origin prompt. */
export function requestNativeLocation(bridge: LocationBridge, success: LocationSuccess, error: LocationError, options: PositionOptions) {
  void bridge.getCurrentPosition(options).then(success, (failure: unknown) => {
    const code = (failure as { code?: string } | null)?.code;
    error({ code: code === "PERMISSION_DENIED" ? 1 : code === "TIMEOUT" ? 3 : 2 });
  });
}
