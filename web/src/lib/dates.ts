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

// The month of a date with no time ("2025-01" or "2025-01-21", as your resume states a role) is read in UTC, so no time
// zone moves it into the month before; the month of an instant is the one it falls in where you are.
const MONTH = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric", timeZone: "UTC" });
const LOCAL_MONTH = new Intl.DateTimeFormat(undefined, { month: "short", year: "numeric" });
const YEAR = /^\d{4}$/;
const STATED = /^\d{4}(-\d{2}){0,2}$/; // a date as written: a year, a month or a day, and no time

/** A date as precisely as it was written: "Mar 4, 2001", "Mar 2001" or "2001"; anything else as it is. */
export function formatStatedDate(when: string): string {
  if (YEAR.test(when)) return when;
  if (/^\d{4}-\d{2}$/.test(when)) {
    const d = parse(`${when}-01`);
    return d ? MONTH.format(d) : when;
  }
  return formatDay(when) || when;
}

/** One end of a span of months: a year written alone stays the year; a month or a day is its month, read in UTC;
 *  an instant is the month it falls in where you are. */
function monthEnd(when: string): { text: string; at: Date; format: Intl.DateTimeFormat | null } | null {
  if (YEAR.test(when)) return { text: when, at: new Date(Date.UTC(Number(when), 0, 1)), format: null };
  const stated = STATED.test(when);
  const at = parse(stated && when.length === 7 ? `${when}-01` : when);
  if (!at) return null;
  const format = stated ? MONTH : LOCAL_MONTH;
  return { text: format.format(at), at, format };
}

/** "Jan 2025 – May 2026", "2022 – 2026", "since Jul 2026", or "" without a start: each end as precisely as it was
 *  written, never a month a year alone doesn't state. */
export function formatMonthRange(from: string | null | undefined, to: string | null | undefined): string {
  const a = from ? monthEnd(from) : null, b = to ? monthEnd(to) : null;
  if (!a) return "";
  if (!b) return `since ${a.text}`;
  if (a.format && a.format === b.format) return a.format.formatRange(a.at, b.at < a.at ? a.at : b.at);
  return a.text === b.text ? a.text : `${a.text} – ${b.text}`;
}

/** "Mar 4 – Jun 1, 2001", or a single day when both ends fall on it. */
export function formatDayRange(from: When, to: When): string {
  const a = parse(from), b = parse(to);
  if (!a || !b) return formatDay(from) || formatDay(to);
  const fmt = dateOnly(from) && dateOnly(to) ? DATE : DAY;
  return a <= b ? fmt.formatRange(a, b) : fmt.formatRange(b, a);
}
