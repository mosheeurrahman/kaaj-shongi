import "./SchedulingSlots.css";

export default function SlotStatusLegend() {
  return (
    <ul className="schedule-legend" aria-label="Slot status legend">
      <li className="schedule-slot--free">Free</li>
      <li className="schedule-slot--pending">Pending</li>
      <li className="schedule-slot--occupied">Occupied</li>
    </ul>
  );
}
