import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth.js";
import { useBookingRequest } from "../../hooks/useBookingRequest.js";
import { earningsPath } from "../../routes/earningsPath.js";
import {
  exportEarningsCsv, getEarningsCategories, getEarningsSeries, getEarningsSummary,
  listEarningsFilterCategories, listEarningsHistory,
} from "../../services/providerEarningsService.js";
import { bookingStatusLabel, formatBookingTime, formatPaymentAmount } from "../../utils/bookingFormatting.js";
import { EarningsCategoryChart, EarningsTrendChart } from "./EarningsCharts.jsx";
import { EarningsError, EarningsReportState } from "./EarningsReportState.jsx";
import { dateRanges, earningsPeriods, formatEarningsDate, isEarningsDateRange, readEarningsFilters } from "./earningsFilters.js";
import "./ProviderEarningsPage.css";

const countFormat = new Intl.NumberFormat("en-BD");
const money = formatPaymentAmount;

function PaidStatus({ status }) {
  return <span className={`earnings-status earnings-status--${status}`}>{bookingStatusLabel(status)}</span>;
}

function EarningsExport({ filters }) {
  const [isExporting, setIsExporting] = useState(false);
  const [exportError, setExportError] = useState(null);
  const exportRequest = useRef(null);

  useLayoutEffect(() => () => {
    exportRequest.current?.abort();
    exportRequest.current = null;
  }, []);

  async function downloadReport() {
    if (exportRequest.current) return;
    const controller = new AbortController();
    exportRequest.current = controller;
    setExportError(null);
    setIsExporting(true);
    try {
      const csv = await exportEarningsCsv(filters, controller.signal);
      if (controller.signal.aborted) return;
      const url = URL.createObjectURL(csv);
      const link = document.createElement("a");
      link.href = url;
      link.download = "provider-earnings.csv";
      document.body.append(link);
      link.click();
      link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (error) {
      if (!controller.signal.aborted) setExportError(error);
    } finally {
      if (exportRequest.current === controller) {
        exportRequest.current = null;
        setIsExporting(false);
      }
    }
  }

  return (
    <div className="earnings-export">
      <button type="button" className="earnings-button earnings-button--primary" onClick={downloadReport}
        disabled={isExporting}>{isExporting ? "Preparing CSV…" : "Export CSV"}</button>
      {exportError && <EarningsError error={exportError} fallback="Could not export earnings." onRetry={downloadReport} />}
    </div>
  );
}

function FilterBar({ range, startDate, endDate, categoryId, categories, onRange, onCategory }) {
  const defaults = startDate && endDate ? { startDate, endDate } : readEarningsFilters(new URLSearchParams());
  const [showCustom, setShowCustom] = useState(range === "custom");
  const [draftStart, setDraftStart] = useState(defaults.startDate);
  const [draftEnd, setDraftEnd] = useState(defaults.endDate);
  const [dateError, setDateError] = useState("");
  const options = categories.data ?? [];
  const needsSelectedOption = categoryId && !options.some((category) => category.id === categoryId);

  function handleRange(event) {
    const selected = event.target.value;
    setShowCustom(selected === "custom");
    setDateError("");
    if (selected !== "custom") onRange(selected);
  }

  function applyCustom(event) {
    event.preventDefault();
    if (!isEarningsDateRange(draftStart, draftEnd)) {
      setDateError("Choose a start date on or before the end date.");
      return;
    }
    setDateError("");
    onRange("custom", draftStart, draftEnd);
  }

  return (
    <section className="earnings-panel earnings-filter" aria-labelledby="earnings-filters-heading">
      <form className="earnings-filter__form" onSubmit={applyCustom}>
        <h2 id="earnings-filters-heading">Report filters</h2>
        <div className="earnings-filter__controls">
          <label>
            Date range
            <select value={showCustom ? "custom" : range} onChange={handleRange}>
              {dateRanges.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          </label>
          <label>
            Service category
            <select value={categoryId} onChange={(event) => onCategory(event.target.value)}>
              <option value="">All categories</option>
              {needsSelectedOption && <option value={categoryId}>Selected category</option>}
              {options.map(({ id, name }) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          {showCustom && (
            <>
              <label>
                Start date
                <input aria-describedby={dateError ? "earnings-date-error" : undefined} type="date"
                  required value={draftStart} onChange={(event) => setDraftStart(event.target.value)} />
              </label>
              <label>
                End date
                <input aria-describedby={dateError ? "earnings-date-error" : undefined} type="date"
                  required value={draftEnd} onChange={(event) => setDraftEnd(event.target.value)} />
              </label>
              <button className="earnings-button earnings-button--primary" type="submit">Apply dates</button>
            </>
          )}
        </div>
        {dateError && <p id="earnings-date-error" className="earnings-state--error" role="alert">{dateError}</p>}
        {categories.isLoading && <p className="earnings-muted" role="status">Loading categories…</p>}
        {categories.error && (
          <EarningsError error={categories.error} fallback="Could not load service categories." onRetry={categories.retry} />
        )}
        <p className="earnings-filter__range">
          {range === "all" ? "All time" : `${formatEarningsDate(startDate)} – ${formatEarningsDate(endDate)}`}
          <span>Asia/Dhaka</span>
        </p>
      </form>
    </section>
  );
}

function SummaryMetrics({ summary }) {
  const { filtered } = summary;
  const amounts = [
    ["Net earnings", money(filtered.net_poisha)],
    ["Gross earnings", money(filtered.gross_poisha)],
    ["Commission", money(filtered.commission_poisha)],
    ["Refund adjustments", money(filtered.refund_poisha)],
  ];
  const jobs = [
    ["Completed jobs", countFormat.format(summary.completed_jobs)],
    ["Paid completed jobs", countFormat.format(filtered.paid_completed_jobs)],
    ["Avg. net per paid job", money(filtered.average_net_poisha)],
  ];
  return (
    <>
      <dl className="earnings-metrics">
        {amounts.map(([label, value], index) => (
          <div className={index === 0 ? "earnings-panel earnings-metric earnings-metric--net" : "earnings-panel earnings-metric"}
            key={label}>
            <dt>{label}</dt><dd>{value}</dd>
          </div>
        ))}
      </dl>
      <dl className="earnings-panel earnings-metrics earnings-metrics--jobs">
        {jobs.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
      </dl>
      <p className="earnings-metrics__note">
        Earnings use the payment date for normal bookings and the settlement date for disputes. Completed jobs use the completion date.
      </p>
    </>
  );
}

function JobHistory({ data, page, search, onPage }) {
  const hasEntries = data.items.length > 0;
  return (
    <>
      {!hasEntries && <p className="earnings-state">{page > 1 ? "No earnings on this page." : "No payments match these filters."}</p>}
      {hasEntries && (
        <div className="earnings-table-wrap">
          <table className="earnings-table" aria-label="Booking earnings" role="table">
            <thead role="rowgroup">
              <tr role="row">
                {["Booking", "Earnings date", "Gross", "Commission", "Refund adjustment", "Net", "Status"].map((label) => (
                  <th key={label} role="columnheader" scope="col">{label}</th>
                ))}
              </tr>
            </thead>
            <tbody role="rowgroup">
              {data.items.map((job) => (
                <tr key={job.booking_id} role="row">
                  <th role="rowheader" scope="row">
                    <Link to={{ pathname: `${earningsPath}/jobs/${job.booking_id}`, search }}
                      aria-label={`View payment details for booking ${job.booking_id}`}>
                      #{job.booking_id.slice(-8).toUpperCase()}
                    </Link>
                  </th>
                  <td role="cell" data-label="Earnings date"><time dateTime={job.recognized_at}>{formatBookingTime(job.recognized_at)}</time></td>
                  <td role="cell" data-label="Gross">{money(job.gross_poisha)}</td>
                  <td role="cell" data-label="Commission">{money(job.commission_poisha)}</td>
                  <td role="cell" data-label="Refund adjustment">{job.refund_poisha ? money(job.refund_poisha) : "—"}</td>
                  <td role="cell" data-label="Net"><strong>{money(job.net_poisha)}</strong></td>
                  <td role="cell" data-label="Status"><PaidStatus status={job.payment_status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {(page > 1 || data.has_more) && (
        <nav className="earnings-pagination" aria-label="Payment history pages">
          <button className="earnings-button" type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
          <span>Page {page}</span>
          <button className="earnings-button" type="button" disabled={!data.has_more || page >= 1_000_000}
            onClick={() => onPage(page + 1)}>Next</button>
        </nav>
      )}
    </>
  );
}

export default function ProviderEarningsPage() {
  const { accessToken, account } = useAuth();
  const [search, setSearch] = useSearchParams();
  const { range, startDate, endDate, categoryId, period, page } = readEarningsFilters(search);
  const filters = useMemo(() => ({ startDate, endDate, categoryId }), [startDate, endDate, categoryId]);
  const loadSummary = useCallback((signal) => getEarningsSummary(filters, signal), [filters]);
  const loadSeries = useCallback((signal) => getEarningsSeries(filters, period, signal), [filters, period]);
  const loadRanking = useCallback((signal) => getEarningsCategories(filters, 6, signal), [filters]);
  const loadHistory = useCallback((signal) => listEarningsHistory(filters, page, signal), [filters, page]);
  const summary = useBookingRequest(loadSummary, { refreshKey: accessToken });
  const series = useBookingRequest(loadSeries, { refreshKey: accessToken });
  const ranking = useBookingRequest(loadRanking, { refreshKey: accessToken });
  const history = useBookingRequest(loadHistory, { refreshKey: accessToken });
  const categories = useBookingRequest(listEarningsFilterCategories, { refreshKey: accessToken });
  const lifetime = summary.data?.lifetime;

  function updateQuery(entries, resetPage = false) {
    const next = new URLSearchParams(search);
    for (const [key, value] of Object.entries(entries)) {
      if (value) next.set(key, String(value));
      else next.delete(key);
    }
    if (resetPage) next.delete("page");
    if (next.toString() !== search.toString()) setSearch(next);
  }

  function handleRange(nextRange, start = "", end = "") {
    updateQuery({ range: nextRange === "30d" ? "" : nextRange, start_date: start, end_date: end }, true);
  }

  function refresh() {
    for (const request of [summary, series, ranking, history, categories]) request.retry();
  }

  return (
    <div className="provider-earnings">
      <header className="earnings-heading">
        <div>
          <h1>Earnings</h1>
          <p>Track simulated income and refunds from your completed bookings.</p>
        </div>
        <div className="earnings-heading__actions">
          <button type="button" className="earnings-button" onClick={refresh}
            disabled={summary.isLoading || series.isLoading || ranking.isLoading || history.isLoading}>Refresh</button>
          <EarningsExport key={`${account?.id}:${startDate}:${endDate}:${categoryId}`} filters={filters} />
        </div>
      </header>

      <section className="earnings-lifetime" aria-labelledby="earnings-lifetime-heading">
        <h2 id="earnings-lifetime-heading">Lifetime net earnings</h2>
        {summary.isLoading && <span role="status">Loading lifetime earnings…</span>}
        {lifetime && (
          <>
            <strong>{money(lifetime.net_poisha)}</strong>
            <span>
              {countFormat.format(lifetime.paid_completed_jobs)} paid completed {lifetime.paid_completed_jobs === 1 ? "job" : "jobs"}
            </span>
          </>
        )}
        {summary.error && <span>Lifetime earnings unavailable</span>}
      </section>

      <FilterBar key={`${range}:${startDate}:${endDate}`} range={range} {...filters} categories={categories}
        onRange={handleRange} onCategory={(value) => updateQuery({ category_id: value }, true)} />

      <section aria-label="Earnings and jobs for the selected filters" aria-busy={summary.isLoading}>
        <EarningsReportState request={summary} label="earnings totals">
          {(data) => <SummaryMetrics summary={data} />}
        </EarningsReportState>
      </section>

      <div className="earnings-analytics">
        <section className="earnings-panel earnings-analytics__panel" aria-labelledby="trend-heading" aria-busy={series.isLoading}>
          <div className="earnings-section-heading">
            <h2 id="trend-heading">Earnings over time</h2>
            <div className="earnings-periods" role="group" aria-label="Chart period">
              {earningsPeriods.map(([value, label]) => (
                <button key={value} type="button" aria-pressed={period === value}
                  onClick={() => updateQuery({ period: value === "day" ? "" : value })}>{label}</button>
              ))}
            </div>
          </div>
          <EarningsReportState request={series} label="earnings chart">
            {(data) => data.items.length ? <EarningsTrendChart items={data.items} filters={filters} period={data.period} />
              : <p className="earnings-state">No payment activity in this range.</p>}
          </EarningsReportState>
        </section>
        <section className="earnings-panel earnings-analytics__panel" aria-labelledby="categories-heading" aria-busy={ranking.isLoading}>
          <div className="earnings-section-heading"><h2 id="categories-heading">Top service categories</h2></div>
          <p className="earnings-muted">Ranked by net earnings</p>
          <EarningsReportState request={ranking} label="category rankings">
            {(data) => data.items.length ? <EarningsCategoryChart items={data.items} />
              : <p className="earnings-state">No category earnings for these filters.</p>}
          </EarningsReportState>
        </section>
      </div>

      <section className="earnings-panel earnings-history" aria-labelledby="history-heading" aria-busy={history.isLoading}>
        <div className="earnings-section-heading"><h2 id="history-heading">Payment history</h2></div>
        <EarningsReportState request={history} label="payment history">
          {(data) => <JobHistory data={data} page={page} search={search.toString()}
            onPage={(next) => updateQuery({ page: next === 1 ? "" : next })} />}
        </EarningsReportState>
      </section>
    </div>
  );
}
