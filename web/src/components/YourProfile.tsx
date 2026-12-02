"use client";

import Link from "next/link";
import { useState } from "react";
import { Reader, SourceRows } from "@/components/SourceList";
import { InlineError, Section, Skeleton } from "@/components/ui";
import { api, type YourProfile as Profile } from "@/lib/api";
import { formatMonthRange } from "@/lib/dates";
import { useRequest } from "@/lib/hooks";

const TITLE = "Your profile";

/** Your own panel's profile: where you worked and studied, each role with when and where it comes from (your resume,
 *  your LinkedIn, or you), the projects your resume or LinkedIn names, and the records it is read from. An
 *  organization, a role with its own thread and a project open on the graph; where a role comes from opens its
 *  record. */
export default function YourProfile({ revision = 0, onSelectAction }: {
  revision?: number; onSelectAction: (id: number) => void;
}) {
  const { data, error, retry } = useRequest("you", (signal) => api.you(signal), revision);
  const [viewing, setViewing] = useState<number | null>(null);

  if (error && !data) {
    return <Section title={TITLE}><InlineError message={`Couldn't load your profile. (${String(error)})`} onRetry={retry} /></Section>;
  }
  if (!data) {
    return (
      <Section title={TITLE}>
        <div className="space-y-1.5" role="status" aria-label="Loading your profile">
          <Skeleton className="h-4 w-3/4" /><Skeleton className="h-4 w-2/3" /><Skeleton className="h-4 w-1/2" />
        </div>
      </Section>
    );
  }
  if (!data.history.length && !data.projects.length && !data.documents.length) {
    return (
      <Section title={TITLE}>
        <p className="text-xs leading-relaxed text-muted">
          Nothing describes you yet. Your resume (a file named resume or CV in a folder or Drive you sync) and your
          LinkedIn export list where you worked and studied.
        </p>
        <Link href="/settings" className="mt-1.5 inline-block text-xs font-medium text-accent underline underline-offset-4">
          Add them on the Sources page
        </Link>
      </Section>
    );
  }
  // Roles under their organization, the organization of your newest role first.
  const orgs = new Map<number, { name: string | null; roles: Profile["history"] }>();
  for (const role of data.history) {
    const held = orgs.get(role.org.id) ?? { name: role.org.name, roles: [] };
    held.roles.push(role);
    orgs.set(role.org.id, held);
  }
  const heading = (text: string) => <h4 className="mb-1 text-[11px] font-medium tracking-wide text-muted uppercase">{text}</h4>;

  return (
    <Section title={TITLE}>
      <div className="space-y-3">
        {orgs.size > 0 && (
          <section aria-label="Where you worked and studied">
            {heading("Where you worked and studied")}
            <ul className="space-y-2">
              {[...orgs].map(([id, org]) => (
                <li key={id}>
                  <button type="button" onClick={() => onSelectAction(id)} className="font-medium hover:text-accent hover:underline">
                    {org.name ?? "An organization"}
                  </button>
                  <ul className="mt-0.5 space-y-1 border-l border-line pl-2.5">
                    {org.roles.map((role, i) => (
                      <li key={i} className="text-xs leading-snug">
                        {role.thread !== null
                          ? <button type="button" onClick={() => onSelectAction(role.thread!)} className="text-ink hover:text-accent hover:underline">{role.title || "A role"}</button>
                          : <span className="text-ink">{role.title || "A role"}</span>}
                        <span className="text-muted">
                          {formatMonthRange(role.start, role.end) && ` · ${formatMonthRange(role.start, role.end)}`}{" · "}
                        </span>
                        {role.source !== null
                          ? <button type="button" onClick={() => setViewing(role.source)} className="text-muted underline-offset-2 hover:text-accent hover:underline">from {role.via}</button>
                          : <span className="text-muted">from {role.via}</span>}
                        {role.description && <p className="mt-0.5 line-clamp-2 text-muted">{role.description}</p>}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          </section>
        )}
        {data.projects.length > 0 && (
          <section aria-label="Your projects">
            {heading("Your projects")}
            <ul className="space-y-1 text-xs">
              {data.projects.map((p) => (
                <li key={p.id}>
                  <button type="button" onClick={() => onSelectAction(p.id)} className="font-medium text-ink hover:text-accent hover:underline">{p.name}</button>
                  {formatMonthRange(p.start, p.end) && <span className="text-muted"> · {formatMonthRange(p.start, p.end)}</span>}
                </li>
              ))}
            </ul>
          </section>
        )}
        {data.documents.length > 0 && (
          <section aria-label="Read from">
            {heading("Read from")}
            <SourceRows items={data.documents} />
          </section>
        )}
      </div>
      {viewing !== null && <Reader id={viewing} highlight={[]} onCloseAction={() => setViewing(null)} />}
    </Section>
  );
}
