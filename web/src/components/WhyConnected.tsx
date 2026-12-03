"use client";

import { useState } from "react";
import { SourceRows } from "@/components/SourceList";
import { InlineError, Skeleton } from "@/components/ui";
import { api, type WhyEdge } from "@/lib/api";
import { type Corrected, linkKey } from "@/lib/corrections";
import { formatDay, formatDayRange } from "@/lib/dates";
import { addedBy, linkSentence } from "@/lib/graph-style";
import { useRequest } from "@/lib/hooks";
import { useSourceLabel } from "@/lib/sources";

type Answer = "wrong" | "right" | "remove";

/** Who checked a link the check kept, in words. */
const CHECKED_BY = { evidence: "Settled by its records", model: "Checked by AI", user: "Confirmed by you" } as const;

/** One link: who and how, where it came from (the API says, in plain words), who checked it and their reason, and
 *  the items it came from. An inferred link can be called wrong, one the verifier was unsure about
 *  also right, and one you or an agent added (marked with who) removed. */
function EdgeCard({ e, terms, onAnswer, busy }: { e: WhyEdge; terms: string[]; onAnswer: (e: WhyEdge, a: Answer) => void; busy: boolean }) {
  const by = addedBy(e.origin);
  const [subject, verb, object] = linkSentence(e);
  return (
    <li className="rounded-md border border-line p-2.5">
      <div className="flex items-start gap-2">
        <span className="min-w-0 flex-1 text-sm font-medium break-words">
          {subject} <span className="font-normal text-muted">{verb}</span> {object}
        </span>
        {e.verdict === "unsure" && <span className="shrink-0 rounded bg-hover px-1.5 py-px text-[10px] text-muted">To check</span>}
        {e.verdict === "keep" && e.checked_by && !by && (
          <span className="shrink-0 rounded bg-hover px-1.5 py-px text-[10px] text-muted">{CHECKED_BY[e.checked_by]}</span>
        )}
        {by && (
          <span className="shrink-0 rounded bg-hover px-1.5 py-px text-[10px] text-muted">{by === "you" ? "Yours" : `Added by ${by}`}</span>
        )}
      </div>
      {e.reason
        ? <p className="mt-1 text-xs leading-relaxed text-soft">{e.reason}</p>
        : <p className="mt-1 text-xs text-muted">
            {e.why && <span className="text-soft">{e.why[0].toUpperCase() + e.why.slice(1)}. </span>}
            {e.how}
          </p>}
      {e.evidence.length > 0 && <div className="mt-2"><SourceRows items={e.evidence} highlight={terms} /></div>}
      <div className="mt-2 flex gap-3 text-xs">
        {e.verdict === "unsure" && (
          <button type="button" disabled={busy} onClick={() => onAnswer(e, "right")}
            className="text-muted hover:text-accent hover:underline disabled:opacity-50">This is right</button>
        )}
        {!e.stated && !by && (
          <button type="button" disabled={busy} onClick={() => onAnswer(e, "wrong")}
            className="text-muted hover:text-danger hover:underline disabled:opacity-50">This is wrong</button>
        )}
        {by && (
          <button type="button" disabled={busy} onClick={() => onAnswer(e, "remove")}
            className="text-muted hover:text-danger hover:underline disabled:opacity-50">Remove</button>
        )}
      </div>
    </li>
  );
}

/** The evidence behind a link: what two people actually share. */
export default function WhyConnected({ a, b, revision, onCloseAction, onOpenAction, onCorrectedAction }: {
  a: number; b: number;
  /** Bumped after every correction: the panel loads again to show its result. */
  revision: number;
  onCloseAction: () => void; onOpenAction: (id: number) => void;
  /** A correction made here: the page says what changed and when it applies, offers Undo and shows the result. */
  onCorrectedAction: (c: Corrected) => void;
}) {
  const { data: r, error: loadError, retry } = useRequest(`${a}-${b}`, (signal) => api.explain(a, b, signal), revision);
  const sourceLabel = useSourceLabel();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = (failed: string, act: () => Promise<Corrected>) => {
    if (saving) return;
    setSaving(true);
    setError(null);
    act().then(onCorrectedAction).catch((e) => setError(`${failed} (${String(e)})`)).finally(() => setSaving(false));
  };

  // "This is wrong": your verdict removes the link and keeps it gone on every rebuild. "This is right" answers a link
  // the verifier was unsure about. "Remove" takes out a link you or an agent added; its Undo brings it back.
  const answer = (edge: WhyEdge, a: Answer) => {
    if (a === "wrong") {
      run("Couldn't remove it.", async () => {
        const res = await api.edgeIsWrong(edge.id);
        const n = res.edges.length;
        return { text: `Removed ${n} inferred connection${n === 1 ? "" : "s"}.`, answer: res,
          undo: () => api.undoCorrection(res.override_id) };
      });
    } else if (a === "right") {
      run("Couldn't save that.", async () => ({ text: "Marked as right: the checks learn from it.", answer: await api.edgeIsRight(edge.id) }));
    } else {
      run("Couldn't remove it.", async () => {
        const res = await api.removeLink(edge.id);
        const by = addedBy(edge.origin);
        return { text: by === "you" ? "Removed the connection you added." : `Removed the connection ${by} added.`,
          answer: res, undo: () => api.undoCorrection(res.override_id),
          link: { key: linkKey(edge.src, edge.dst, edge.type), shown: false } };
      });
    }
  };

  const undo = (overrideId: number) =>
    run("Couldn't undo the removal.", async () => ({ text: "Brought the connection back.", answer: await api.undoCorrection(overrideId) }));

  return (
    <div className="space-y-4 p-4 text-sm">
      <div className="flex items-start gap-2">
        <h2 className="text-base font-semibold leading-snug">
          {r ? <>Why {r.a.name} and {r.b.name} are connected</> : "Why they're connected"}
        </h2>
        <button type="button" onClick={onCloseAction} aria-label="Close" className="btn-close ml-auto">×</button>
      </div>

      {loadError !== undefined && !r && <InlineError message={`Couldn't load the connection. (${String(loadError)})`} onRetry={retry} />}
      {error && <InlineError message={error} />}
      {!r && loadError === undefined && (
        <div className="space-y-2" role="status" aria-label="Loading connection">
          <Skeleton className="h-4 w-full" /><Skeleton className="h-16 w-full" /><Skeleton className="h-16 w-full" />
        </div>
      )}

      {r && (
        <>
          <p className="text-muted">
            {r.messages > 0 && <>{r.messages} message{r.messages === 1 ? "" : "s"} together
              across {r.conversation_count} conversation{r.conversation_count === 1 ? "" : "s"}</>}
            {r.messages > 0 && r.events.length > 0 && ", and "}
            {r.events.length > 0 && <>{r.events.length} shared event{r.events.length === 1 ? "" : "s"}</>}
            {r.messages === 0 && r.events.length === 0 && !r.direct.length && !r.path && !r.corrections.length && "No connection found within three steps."}
          </p>

          {r.corrections.length > 0 && (
            <section aria-label="Earlier corrections">
              <h3 className="mb-2 text-xs font-medium text-muted">Earlier corrections</h3>
              <ul className="space-y-2">
                {r.corrections.map((c) => (
                  <li key={c.override_id ?? `${c.src}-${c.dst}`} className="rounded-md border border-line p-2.5">
                    <p className="text-xs leading-relaxed text-soft">
                      You rejected inferred connections between {c.src_name} and {c.dst_name} on{" "}
                      {formatDay(c.updated_at)}. This also blocks later inferred links between them.
                    </p>
                    {c.reason && <p className="mt-1 text-xs text-muted">{c.reason}</p>}
                    {c.override_id !== null && (
                      <button type="button" disabled={saving} onClick={() => undo(c.override_id!)} className="btn-link mt-2">
                        Undo removal
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {r.direct.length > 0 && (
            <section aria-label="Why linked">
              <h3 className="mb-2 text-xs font-medium text-muted">Why they&apos;re linked</h3>
              <ul className="space-y-2">{r.direct.map((e) => <EdgeCard key={e.id} e={e} terms={[r.a.name, r.b.name]} onAnswer={answer} busy={saving} />)}</ul>
            </section>
          )}

          {r.direct.length === 0 && r.path && (
            <section aria-label="Path">
              <h3 className="mb-2 text-xs font-medium text-muted">
                {r.path.length <= 2 ? "How they're linked" : `Linked through ${r.path.length - 1} other thing${r.path.length === 2 ? "" : "s"}`}
              </h3>
              <ul className="space-y-2">{r.path.map((e) => <EdgeCard key={e.id} e={e} terms={[r.a.name, r.b.name]} onAnswer={answer} busy={saving} />)}</ul>
            </section>
          )}

          {r.shared.length > 0 && (
            <section aria-label="Latest messages together">
              <h3 className="mb-2 text-xs font-medium text-muted">Latest messages together</h3>
              <SourceRows items={r.shared} highlight={[r.a.name, r.b.name]} />
            </section>
          )}

          {r.conversations.length > 0 && (
            <section aria-label="Conversations">
              <h3 className="mb-2 text-xs font-medium text-muted">
                {r.conversation_count > r.conversations.length
                  ? `Conversations: the ${r.conversations.length} busiest of ${r.conversation_count}`
                  : "Conversations"}
              </h3>
              <ul className="space-y-2">
                {r.conversations.map((c) => (
                  <li key={c.thread_id ?? `${c.thread}-${c.first}`} className="rounded-md border border-line p-2.5">
                    {c.thread_id !== null ? (
                      <button type="button" onClick={() => onOpenAction(c.thread_id!)} className="text-left font-medium hover:underline">
                        {c.thread || "Untitled conversation"}
                      </button>
                    ) : <span className="font-medium">{c.thread || "Untitled conversation"}</span>}
                    <div className="mt-0.5 text-xs text-muted">
                      {c.messages} together{c.people > 2 ? `, ${c.people} people in it` : ""} ·{" "}
                      {formatDayRange(c.first, c.last)} · {sourceLabel(c.source)}
                    </div>
                    {c.excerpt && (
                      <p className="mt-1.5 line-clamp-3 whitespace-pre-wrap text-xs leading-relaxed text-soft">
                        {c.excerpt.trim()}
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          )}

          {r.events.length > 0 && (
            <section aria-label="Events together">
              <h3 className="mb-2 text-xs font-medium text-muted">Events together</h3>
              <ul className="space-y-1">
                {r.events.map((e) => (
                  <li key={e.id} className="flex gap-2">
                    <button type="button" onClick={() => onOpenAction(e.id)} className="truncate text-left hover:underline">{e.name}</button>
                    <span className="ml-auto shrink-0 text-xs text-muted">{formatDay(e.at)}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </>
      )}
    </div>
  );
}
