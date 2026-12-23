import { useId } from "react";
import {
  Area, Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";
import { formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { buildEarningsChartPoints, formatEarningsDate } from "./earningsFilters.js";

const axisMoney = new Intl.NumberFormat("en-BD", { notation: "compact", maximumFractionDigits: 1 });
const formatAxisMoney = (poisha) => `৳${axisMoney.format(poisha / 100)}`;
const gridColor = "var(--color-chart-grid)";
const netColor = "var(--color-chart-net)";
const grossColor = "var(--color-chart-gross)";
const axisTick = { fill: "var(--color-chart-axis)", fontSize: 11 };

function ChartTooltip({ active, payload, period }) {
  const item = payload?.[0]?.payload;
  if (!active || !item) return null;
  return (
    <div className="earnings-tooltip" role="status" aria-live="polite">
      <strong>{period ? formatEarningsDate(item.timestamp, { period }) : item.category_name}</strong>
      <dl>
        <div><dt>Gross earnings</dt><dd>{formatPaymentAmount(item.gross_poisha)}</dd></div>
        <div><dt>Net earnings</dt><dd>{formatPaymentAmount(item.net_poisha)}</dd></div>
        <div><dt>Paid jobs</dt><dd>{item.paid_completed_jobs}</dd></div>
      </dl>
    </div>
  );
}

export function EarningsTrendChart({ items, filters, period }) {
  const fillId = useId();
  const points = buildEarningsChartPoints(items, { ...filters, period });
  const stride = Math.max(1, Math.ceil((points.length - 1) / 4));
  const ticks = points.filter((_, index) => index % stride === 0 || index === points.length - 1)
    .map((point) => point.timestamp);
  const dot = points.length === 1 ? { r: 4 } : false;
  // A single period needs space on either side of its point.
  const domain = points.length === 1
    ? [points[0].timestamp - 43_200_000, points[0].timestamp + 43_200_000]
    : ["dataMin", "dataMax"];
  return (
    <>
      <ul className="earnings-chart-key" aria-label="Chart series">
        <li><span className="earnings-chart-key__net" />Net earnings</li>
        <li><span className="earnings-chart-key__gross" />Gross earnings</li>
      </ul>
      <div className="earnings-chart earnings-chart--trend">
        <ResponsiveContainer width="100%" height="100%" minWidth={0}>
          <ComposedChart data={points} margin={{ top: 10, right: 14, bottom: 4, left: 0 }}
            title="Gross and net earnings in BDT over time">
            <defs>
              <linearGradient id={fillId} x1="0" x2="0" y1="0" y2="1">
                <stop offset="0%" stopColor={netColor} stopOpacity={0.2} />
                <stop offset="100%" stopColor={netColor} stopOpacity={0.015} />
              </linearGradient>
            </defs>
            <CartesianGrid vertical={false} stroke={gridColor} strokeDasharray="4 4" />
            <XAxis dataKey="timestamp" type="number" scale="time" domain={domain} ticks={ticks} tick={axisTick}
              minTickGap={18} tickLine={false} axisLine={false} tickMargin={9}
              tickFormatter={(value) => formatEarningsDate(value, { tick: true, period })} />
            <YAxis width={54} tick={axisTick} tickLine={false} axisLine={false} tickFormatter={formatAxisMoney}
              domain={[0, (max) => Math.max(max, 100)]} allowDecimals={false} />
            <Tooltip content={<ChartTooltip period={period} />} />
            <Area dataKey="net_poisha" name="Net earnings" type="linear" stroke={netColor} strokeWidth={2.5}
              fill={`url(#${fillId})`} dot={dot} isAnimationActive={false} />
            <Line dataKey="gross_poisha" name="Gross earnings" type="linear" stroke={grossColor} strokeWidth={1.6}
              strokeDasharray="5 5" dot={dot} isAnimationActive={false} />
          </ComposedChart>
        </ResponsiveContainer>
      </div>
    </>
  );
}

export function EarningsCategoryChart({ items }) {
  if (items.every((item) => item.net_poisha === 0)) {
    return (
      <dl className="earnings-detail-list">
        {items.map((item) => (
          <div key={item.category_id}>
            <dt>{item.category_name}</dt><dd>{formatPaymentAmount(item.net_poisha)}</dd>
          </div>
        ))}
      </dl>
    );
  }
  return (
    <div className="earnings-chart" style={{ height: Math.max(138, items.length * 43 + 40) }}>
      <ResponsiveContainer width="100%" height="100%" minWidth={0}>
        <BarChart data={items} layout="vertical" title="Highest-earning categories ranked by net earnings in BDT"
          margin={{ top: 4, right: 15, left: 0, bottom: 6 }}>
          <CartesianGrid horizontal={false} stroke={gridColor} strokeDasharray="4 4" />
          <XAxis type="number" tick={axisTick} axisLine={false} tickLine={false} tickFormatter={formatAxisMoney}
            domain={[0, (max) => Math.max(max, 100)]} tickCount={4} />
          <YAxis type="category" dataKey="category_name" width={106} tick={axisTick} axisLine={false}
            tickLine={false} tickFormatter={(name) => name.length > 16 ? `${name.slice(0, 15)}…` : name} />
          <Tooltip content={<ChartTooltip />} cursor={{ fill: "var(--color-chart-cursor)" }} />
          <Bar dataKey="net_poisha" name="Net earnings" fill={netColor} radius={[0, 4, 4, 0]} barSize={14}
            isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
