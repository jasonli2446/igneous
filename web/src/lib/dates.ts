// Dates as the app shows them, in the reader's locale and time zone. Each formatter takes the API's ISO strings (or a
// Date) and returns "" for a missing or unreadable date, so the caller decides what an absent date reads as. A value
// with no time ("2001-03-04": an all-day event, the day a LinkedIn connection was made) is that date in every zone:
// it is read in UTC, where it starts, so a zone west of UTC never shows it as the evening before.

type When = string | Date | null | undefined;

const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeZone: "UTC" });
const DAY_TIME = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const DATE_ONLY = /^\d{4}-\d{2}-\d{2}$/;

/** Whether the API gave `when` as a date with no time. */
const dateOnly = (when: When): boolean => typeof when === "string" && DATE_ONLY.test(when);

function parse(when: When): Date | null {
  if (!when) return null;
  const d = new Date(when);
  return Number.isNaN(d.getTime()) ? null : d;
}

/** "Mar 4, 2001" */
export function formatDay(when: When): string {
  const d = parse(when);
  return d ? (dateOnly(when) ? DATE : DAY).format(d) : "";
}

/** "Mar 4, 2001, 3:05 PM", or "Mar 4, 2001" for a date with no time. */
export function formatDayTime(when: When): string {
  const d = parse(when);
  return d ? (dateOnly(when) ? DATE : DAY_TIME).format(d) : "";
}

// Months of a span the API gives as dates ("2025-01-01" for January 2025): read in UTC, so no time zone moves a
// month's first day into the month before.
const MONTH = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric", timeZone: "UTC" });

/** A date as precisely as it was written: "Mar 4, 2001", "Mar 2001" or "2001"; anything else as it is. */
export function formatStatedDate(when: string): string {
  if (/^\d{4}$/.test(when)) return when;
  if (/^\d{4}-\d{2}$/.test(when)) {
    const d = parse(`${when}-01`);
    return d ? MONTH.format(d) : when;
  }
  return formatDay(when) || when;
}

/** "Jan 2025 – May 2026", "since Jul 2026", or "" without a start. */
export function formatMonthRange(from: string | null | undefined, to: string | null | undefined): string {
  const a = parse(from), b = parse(to);
  if (!a) return "";
  return b ? MONTH.formatRange(a, b < a ? a : b) : `since ${MONTH.format(a)}`;
}

/** "Mar 4 – Jun 1, 2001", or a single day when both ends fall on it. */
export function formatDayRange(from: When, to: When): string {
  const a = parse(from), b = parse(to);
  if (!a || !b) return formatDay(from) || formatDay(to);
  const fmt = dateOnly(from) && dateOnly(to) ? DATE : DAY;
  return a <= b ? fmt.formatRange(a, b) : fmt.formatRange(b, a);
}
