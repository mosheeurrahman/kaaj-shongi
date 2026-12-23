import { useCallback, useEffect, useState } from "react";
import { getProviderAvailability } from "../services/schedulingService.js";
import { bookingDateRange, isCalendarDate, normalizeSlots } from "../utils/bookingSchedule.js";
import { useBookingRequest } from "./useBookingRequest.js";

export function useProviderAvailability({ providerId, initialDate, initialSlots, excludeBookingId }) {
  const { first, last } = bookingDateRange();
  const useInitialDate = isCalendarDate(initialDate) && initialDate >= first && initialDate <= last;
  const [date, setDate] = useState(() => useInitialDate ? initialDate : first);
  const [chosenSlots, setChosenSlots] = useState(() => useInitialDate ? normalizeSlots(initialSlots) : []);
  const validDate = isCalendarDate(date) && date >= first && date <= last;
  const load = useCallback((signal) => getProviderAvailability({ providerId, date, excludeBookingId }, signal),
    [providerId, date, excludeBookingId]);
  const request = useBookingRequest(providerId && validDate ? load : null, { refreshIntervalMs: 30000 });
  const retry = request.retry;
  useEffect(() => {
    window.addEventListener("focus", retry);
    return () => window.removeEventListener("focus", retry);
  }, [retry]);
  const selectable = request.data?.is_date_available && !request.data.is_holiday
    ? request.data.slots.filter((slot) => slot.is_available && slot.status === "free").map((slot) => slot.slot_number)
    : [];
  const selectedSlots = chosenSlots.filter((slot) => selectable.includes(slot));

  function changeDate(value) {
    setDate(value);
    setChosenSlots([]);
  }

  function toggleSlot(slot) {
    if (!selectable.includes(slot)) return;
    setChosenSlots(selectedSlots.includes(slot)
      ? selectedSlots.filter((selected) => selected !== slot)
      : normalizeSlots([...selectedSlots, slot]));
  }

  function refresh(unavailableSlots = []) {
    setChosenSlots((slots) => slots.filter((slot) => !unavailableSlots.includes(slot)
      && (!request.data || selectable.includes(slot))));
    request.retry();
  }

  return { ...request, date, validDate, first, last, selectedSlots, changeDate, toggleSlot, refresh };
}
