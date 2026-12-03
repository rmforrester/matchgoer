/** Web implementation; native bundling replaces this module with Core Location. */
export type LocationPosition = { coords: { latitude: number; longitude: number; accuracy: number }; timestamp: number };
export type LocationFailure = { code: number };
export type LocationSuccess = (position: LocationPosition) => void;
export type LocationError = (error: LocationFailure) => void;

export function locationAvailable() { return typeof navigator !== "undefined" && !!navigator.geolocation; }
export function getCurrentLocation(success: LocationSuccess, error: LocationError, options: PositionOptions) {
  navigator.geolocation.getCurrentPosition(success, error, options);
}
