import "./SchedulingSlots.css";

export default function SlotStatusLegend() {
  return (
    <ul className="schedule-legend" aria-label="Slot status legend">
      <li className="schedule-slot--free">Available</li>
      <li className="schedule-slot--pending">Pending</li>
      <li className="schedule-slot--occupied">Occupied</li>
      <li className="schedule-slot--blocked">Unavailable</li>
      <li className="schedule-slot--elapsed">Elapsed</li>
    </ul>
  );
}
