"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Reader, SourceRows } from "@/components/SourceList";
import { InlineError, Section } from "@/components/ui";
import { api, ApiError, type Briefing, type ResearchRun, type ResearchStep, type ResearchStop } from "@/lib/api";
import { formatDayTime, formatStatedDate } from "@/lib/dates";
import { useSourcesAnswer } from "@/lib/sources";

const TITLE = "Briefing";
const POLL_MS = 1000;

/** Why the research stopped, as the end of "Stopped: …". */
const STOPPED: Record<ResearchStop, string> = {
  answered: "it had what it needed",
  turns: "it used all its turns",
  tool_calls: "it used all its tool calls",
  tokens: "it used its token budget",
  time: "its time ran out",
  unproductive: "two turns in a row found nothing new",
  max_tokens: "a turn ran past its length limit",
  refusal: "the model declined to go on",
  model_error: "the model failed",
};

/** A trace step in one line, as the research went. */
function stepLine(step: ResearchStep): string {
  switch (step.kind) {
    case "turn":
      return `Turn ${step.turn}${step.say ? `: ${step.say.split("\n")[0]}` : ""}`;
    case "tool": {
      const args = Object.entries(step.args).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(", ");
      const read = step.read.length ? `; ${step.read.length} new ${step.read.length === 1 ? "record" : "records"}` : "";
      return `${step.tool}(${args}) → ${step.ok ? step.note : `failed: ${step.note}`}${read}`;
    }
    case "stop":
      return `Stopped: ${STOPPED[step.reason]}${step.detail ? ` (${step.detail})` : ""}`;
    case "report":
      return `Wrote ${step.kept} ${step.kept === 1 ? "statement" : "statements"} citing ${step.records_cited} of the ` +
        `${step.records_read} records read${step.dropped ? `; dropped ${step.dropped} without a valid citation` : ""}`;
  }
}

/** The trace: each model turn and tool call, why it stopped, the briefing written. */
function Trace({ steps }: { steps: ResearchStep[] }) {
  return (
    <ol aria-label="How it researched" className="max-h-48 space-y-0.5 overflow-y-auto rounded-md bg-bg p-2 font-mono text-[11px] leading-relaxed text-soft">
      {steps.map((step, i) => (
        <li key={i} className={`break-words ${step.kind === "tool" ? "pl-3" : ""} ${step.kind === "tool" && !step.ok ? "text-danger" : ""}`}>
          {stepLine(step)}
        </li>
      ))}
    </ol>
  );
}

/** Why "Brief me" can't run, and where to change that: nothing shared with the hosted model (422) or no model (503). */
function Refused({ error, onRetry }: { error: ApiError; onRetry: () => void }) {
  if (error.status !== 422 && error.status !== 503) return <InlineError message={error.detail} onRetry={onRetry} />;
  return (
    <div className="rounded-md border border-line p-3 text-xs" role="status">
      <div className="mb-1 font-medium text-muted">
        {error.status === 503 ? "The hosted model isn't set up" : "Nothing to research with yet"}
      </div>
      <p className="leading-relaxed break-words text-soft">{error.detail}</p>
      <Link href={error.status === 503 ? "/settings#model" : "/settings"} className="mt-2 inline-block font-medium text-accent underline underline-offset-4">
        {error.status === 503 ? "Set up the hosted model" : "Choose what the model may read"}
      </Link>
    </div>
  );
}

/** What "Brief me" needs that isn't there: the hosted model (off, or no key), or a source shared with it. */
function Needs({ what }: { what: "model" | "sources" }) {
  return (
    <div className="rounded-md border border-line p-3 text-xs" role="status">
      <p className="leading-relaxed text-soft">
        {what === "model"
          ? "Brief me calls the hosted model, which isn't set up."
          : "Brief me reads only what you share with the hosted model, and nothing is shared yet."}
      </p>
      <Link href={what === "model" ? "/settings#model" : "/settings"} className="mt-2 inline-block font-medium text-accent underline underline-offset-4">
        {what === "model" ? "Set up the hosted model" : "Choose what the model may read"}
      </Link>
    </div>
  );
}

/** "Brief me": the research agent reads what you share with the hosted model about a person, project or
 *  organization and writes a cited briefing (who is involved and the part each plays, what happened when, what is still
 *  open). The trace shows live while it runs; each citation opens the record it cites. Without the model, or with
 *  nothing shared with it, the panel says what it needs instead. */
export default function ResearchPanel({ id, name, onSelectAction }: {
  id: number; name: string; onSelectAction: (id: number) => void;
}) {
  const [run, setRun] = useState<ResearchRun | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [starting, setStarting] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const model = useSourcesAnswer()?.model;
  const needs = !model ? null : !model.enabled || !model.configured ? "model" : model.sources.length ? null : "sources";

  // Follow the run: poll while it runs, then once more for the cited records' cards. Whether "Brief me" found a
  // briefing made earlier is the POST's to say.
  useEffect(() => {
    if (!run || (run.status !== "running" && run.cards !== undefined)) return;
    const request = new AbortController();
    const timer = setTimeout(() => {
      api.research(run.id, request.signal).then(
        (next) => { if (!request.signal.aborted) setRun({ ...next, cached: run.cached }); },
        (e: unknown) => { if (!request.signal.aborted) setError(e instanceof ApiError ? e : new ApiError(0, String(e))); },
      );
    }, run.status === "running" ? POLL_MS : 0);
    return () => { clearTimeout(timer); request.abort(); };
  }, [run, attempt]);

  async function start() {
    setStarting(true);
    setError(null);
    try {
      setRun(await api.briefMe(id));
    } catch (e) {
      setError(e instanceof ApiError ? e : new ApiError(0, String(e)));
    } finally {
      setStarting(false);
    }
  }

  const following = run !== null && (run.status === "running" || run.cards === undefined);
  if (error && !following) return <Section title={TITLE}><Refused error={error} onRetry={() => void start()} /></Section>;
  if (!run && needs) return <Section title={TITLE}><Needs what={needs} /></Section>;
  if (!run) {
    return (
      <Section title={TITLE}>
        <p className="mb-2 text-xs leading-relaxed text-muted">
          The research agent reads what you share with the hosted model about {name} and writes who is involved, what
          happened when and what is still open, every statement citing the records it read. It calls the paid model
          several times and takes a minute or two.
        </p>
        <button type="button" disabled={starting} onClick={() => void start()} className="btn inline-flex items-center gap-2">
          {starting && <span aria-hidden className="h-3 w-3 animate-spin rounded-full border-2 border-accent border-t-transparent" />}
          {starting ? "Starting…" : "Brief me"}
        </button>
      </Section>
    );
  }
  if (following) {
    const turns = run.trace.filter((s) => s.kind === "turn").length;
    const calls = run.trace.filter((s) => s.kind === "tool").length;
    return (
      <Section title={TITLE}>
        <div role="status" aria-live="polite" className="mb-2 flex items-center gap-2 text-xs text-muted">
          <span aria-hidden className="h-3 w-3 animate-spin rounded-full border-2 border-accent border-t-transparent" />
          {run.status === "running"
            ? `Researching: ${turns} ${turns === 1 ? "turn" : "turns"}, ${calls} tool ${calls === 1 ? "call" : "calls"} so far`
            : "Loading the briefing…"}
        </div>
        {run.trace.length > 0 && <Trace steps={run.trace} />}
        {error && (
          <div className="mt-2">
            <InlineError message={`Couldn't follow the research. (${error.detail})`}
              onRetry={() => { setError(null); setAttempt((n) => n + 1); }} />
          </div>
        )}
      </Section>
    );
  }
  return (
    <Section title={TITLE}>
      {run.status === "failed" ? (
        <div role="alert" className="rounded-md border border-danger/40 p-3 text-xs">
          <div className="mb-1 font-medium text-danger">The research failed</div>
          <p className="leading-relaxed break-words text-soft">{run.error}</p>
          <button type="button" onClick={() => void start()} className="mt-2 font-medium text-accent underline underline-offset-4">Try again</button>
        </div>
      ) : (
        <>
          {run.status === "incomplete" && (
            <div role="status" className="mb-3 rounded-md border border-danger/40 p-3 text-xs">
              <p className="leading-relaxed break-words text-soft">{run.error}</p>
              <button type="button" onClick={() => void start()} className="mt-2 font-medium text-accent underline underline-offset-4">Try again</button>
            </div>
          )}
          {run.report && <BriefingView report={run.report} cards={run.cards ?? []} onSelectAction={onSelectAction} />}
          {run.cached && run.finished_at && (
            <p className="mt-2 text-[11px] text-muted">Written {formatDayTime(run.finished_at)}; nothing in the graph has changed since.</p>
          )}
        </>
      )}
      {run.trace.length > 0 && (
        <details className="mt-3 text-xs">
          <summary className="cursor-pointer text-muted hover:text-ink">
            How it researched{run.usage ? `: ${run.usage.turns} turns, ${run.usage.tool_calls} tool calls, ${run.usage.seconds} s` : ""}
          </summary>
          <div className="mt-1.5"><Trace steps={run.trace} /></div>
        </details>
      )}
    </Section>
  );
}

/** The briefing's sections, each statement followed by numbered citations that open their records; the records cited
 *  last, numbered the same. */
function BriefingView({ report, cards, onSelectAction }: {
  report: Briefing; cards: NonNullable<ResearchRun["cards"]>; onSelectAction: (id: number) => void;
}) {
  const [viewing, setViewing] = useState<number | null>(null);
  const number = new Map(report.sources.map((s, i) => [s.item_id, i + 1]));
  const title = new Map(report.sources.map((s) => [s.item_id, s.title]));

  if (!report.checked.records_read) {
    return <p className="text-xs text-muted">The research found no record it may read about this.</p>;
  }
  if (!report.checked.kept) {
    return <p className="text-xs text-muted">The research read {report.checked.records_read} records but could cite none of what it wrote.</p>;
  }
  const cites = (ids: number[]) => ids.map((i) => (
    <button key={i} type="button" onClick={() => setViewing(i)} aria-label={`Source ${number.get(i)}: ${title.get(i) || "a record"}`}
      className="ml-0.5 rounded bg-accent/15 px-1 align-baseline font-mono text-[10px] text-accent hover:bg-accent/25">
      {number.get(i)}
    </button>
  ));
  const heading = (text: string) => <h4 className="mb-1 text-[11px] font-medium tracking-wide text-muted uppercase">{text}</h4>;

  return (
    <div className="space-y-3 text-sm">
      {report.summary.length > 0 && (
        <div className="space-y-1 leading-relaxed">{report.summary.map((e, i) => <p key={i}>{e.text}{cites(e.cites)}</p>)}</div>
      )}
      {report.people.length > 0 && (
        <section aria-label="People">
          {heading("People")}
          <ul className="space-y-1">
            {report.people.map((p, i) => (
              <li key={i} className="leading-snug">
                {p.node_id !== null
                  ? <button type="button" onClick={() => onSelectAction(p.node_id!)} className="font-medium hover:text-accent hover:underline">{p.name}</button>
                  : <span className="font-medium">{p.name}</span>}
                <span className="text-soft">: {p.role}</span>{cites(p.cites)}
              </li>
            ))}
          </ul>
        </section>
      )}
      {report.timeline.length > 0 && (
        <section aria-label="Timeline">
          {heading("Timeline")}
          <ol className="space-y-1">
            {report.timeline.map((e, i) => (
              <li key={i} className="flex gap-2 leading-snug">
                <span className="w-24 shrink-0 text-xs text-muted">{formatStatedDate(e.date)}</span>
                <span className="min-w-0">{e.event}{cites(e.cites)}</span>
              </li>
            ))}
          </ol>
        </section>
      )}
      {report.open_items.length > 0 && (
        <section aria-label="Open items">
          {heading("Still open")}
          <ul className="list-disc space-y-1 pl-4">
            {report.open_items.map((e, i) => {
              const extra = [e.owner, e.due && `due ${e.due}`].filter(Boolean).join(", ");
              return <li key={i} className="leading-snug">{e.item}{extra && <span className="text-muted"> ({extra})</span>}{cites(e.cites)}</li>;
            })}
          </ul>
        </section>
      )}
      {cards.length > 0 && (
        <section aria-label="Sources cited">
          {heading("Sources")}
          <SourceRows items={cards} note={(c) => `source ${number.get(c.id)}`} />
        </section>
      )}
      <p className="text-[11px] text-muted">
        {report.checked.kept} statements, each citing records the research read ({report.checked.records_cited} of
        {" "}{report.checked.records_read}).
        {report.checked.dropped > 0 && ` ${report.checked.dropped} without a valid citation were left out.`}
      </p>
      {viewing !== null && <Reader id={viewing} highlight={[]} onCloseAction={() => setViewing(null)} />}
    </div>
  );
}
