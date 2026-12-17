export function isBookingAccessError(error) {
  return [401, 403, 404].includes(error?.status);
}

export function isScheduleBehind(booking, progress) {
  return Boolean(booking && progress && progress.schedule_revision > (booking.schedule_history?.length ?? 0));
}

export function matchingBookingProgress(booking, progress) {
  return booking && progress?.schedule_revision === (booking.schedule_history?.length ?? 0) ? progress : null;
}
