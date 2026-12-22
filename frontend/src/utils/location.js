export function hasCoordinates(point) {
  return Number.isFinite(point?.latitude) && Math.abs(point.latitude) <= 90
    && Number.isFinite(point?.longitude) && Math.abs(point.longitude) <= 180;
}

export function hasLocation(point) {
  return hasCoordinates(point) && typeof point.address === "string" && Boolean(point.address.trim());
}
