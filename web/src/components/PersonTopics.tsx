"use client";

import { useState } from "react";
import { SourceRows } from "@/components/SourceList";
import { InlineError, Section, Skeleton } from "@/components/ui";
import { api, type SourceCard, type Topic } from "@/lib/api";
import { formatDayRange } from "@/lib/dates";
import { useRequest } from "@/lib/hooks";

const TITLE = "What you talk about";

/** What you talk about with a person: the subjects of your conversations with them, those of the last 90 days first
 *  ("Lately"), then the rest ("Earlier"), each with how much and when. A topic opens to the life thread and the group
 *  chats it belongs to (each opens on the graph) and its records, newest first, with View and Open. */
export default function PersonTopics({ id, revision = 0, onSelectAction }: {
  id: number; revision?: number; onSelectAction: (id: number) => void;
}) {
  const { data, error, retry } = useRequest(id, (signal) => api.nodeTopics(id, signal), revision);

  if (error && !data) {
    return <Section title={TITLE}><InlineError message={`Couldn't find topics. (${String(error)})`} onRetry={retry} /></Section>;
  }
  if (!data) {
    return (
      <Section title={TITLE}>
        <div className="space-y-1.5" role="status" aria-label="Finding topics">
          <Skeleton className="h-9 w-full" /><Skeleton className="h-9 w-full" /><Skeleton className="h-9 w-4/5" />
        </div>
      </Section>
    );
  }
  if (!data.lately.length && !data.earlier.length) {
    return (
      <Section title={TITLE}>
        <p className="text-xs text-muted">
          {data.records
            ? "Nothing you talk about with them comes up more than once yet."
            : "No conversations with them to read yet. Messages are read once search has indexed them (Rebuild)."}
        </p>
      </Section>
    );
  }
  return (
    <Section title={TITLE}>
      <div className="space-y-3">
        {([["Lately", data.lately, data.more.lately], ["Earlier", data.earlier, data.more.earlier]] as const)
          .filter(([, topics]) => topics.length > 0)
          .map(([label, topics, more]) => (
            <section key={label} aria-label={`${label}: what you talk about`}>
              <h4 className="mb-1 text-[11px] font-medium tracking-wide text-muted uppercase">{label}</h4>
              <ul className="space-y-1">
                {topics.map((t) => <TopicRow key={t.key} person={id} topic={t} lately={label === "Lately"}
                  onSelectAction={onSelectAction} />)}
              </ul>
              {more > 0 && <p className="mt-1 text-[11px] text-muted">and {more} more {more === 1 ? "topic" : "topics"}</p>}
            </section>
          ))}
      </div>
    </Section>
  );
}

/** One topic: its name and how much, and when; open, the thread and group chats it belongs to and its records. */
function TopicRow({ person, topic: t, lately, onSelectAction }: {
  person: number; topic: Topic; lately: boolean; onSelectAction: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [later, setLater] = useState<{ items: SourceCard[]; more: boolean } | null>(null);
  const [loading, setLoading] = useState(false);
  const [moreError, setMoreError] = useState<string | null>(null);
  const shown = [...t.items, ...(later?.items ?? [])];
  const more = later ? later.more : t.records > t.items.length;
  const count = `${t.records} ${t.records === 1 ? "conversation" : "conversations"}`;

  async function showMore() {
    setLoading(true);
    setMoreError(null);
    try {
      const page = await api.topicItems(person, t.key, shown.length, 5);
      setLater({ items: [...(later?.items ?? []), ...page.items], more: page.more });
    } catch (e) {
      setMoreError(`Couldn't load more. (${String(e)})`);
    } finally {
      setLoading(false);
    }
  }

  return (
    <li className="rounded-md border border-line">
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className="flex w-full items-start gap-2 px-2.5 py-2 text-left hover:bg-hover">
        <span className="min-w-0 flex-1">
          <span className="block font-medium break-words">{t.name}</span>
          <span className="block text-xs text-muted">
            {count} · {formatDayRange(t.first, t.last)}{lately && t.recent > 0 && t.recent < t.records ? ` · ${t.recent} lately` : ""}
          </span>
        </span>
        <span aria-hidden className="mt-0.5 shrink-0 text-xs text-muted">{open ? "−" : "+"}</span>
      </button>
      {open && (
        <div className="space-y-2 border-t border-line px-2.5 py-2">
          {(t.thread || t.conversations.length > 0) && (
            <div className="flex flex-wrap gap-1.5 text-xs">
              {t.thread && (
                <button type="button" className="btn-link" onClick={() => onSelectAction(t.thread!.id)}>
                  Part of {t.thread.name}
                </button>
              )}
              {t.conversations.map((c) => (
                <button key={c.id} type="button" className="btn-link" onClick={() => onSelectAction(c.id)}>
                  In {c.name}
                </button>
              ))}
            </div>
          )}
          <SourceRows items={shown} />
          {moreError && <p className="text-xs text-danger">{moreError}</p>}
          {more && (
            <button type="button" disabled={loading} onClick={showMore} className="btn-link text-xs disabled:opacity-50">
              {loading ? "Loading…" : "Show more of it"}
            </button>
          )}
        </div>
      )}
    </li>
  );
}
