// Every color the app draws with outside the stylesheet (section hues for nodes, and the theme's colors for the 3D
// graph), the words for node types, link types and who added a link, and the names nodes carry as labels on the graph.
// Kept free of WebGL imports so it is safe to load during server rendering (importing it from Graph3D would drag
// three.js into SSR and crash with "window is not defined").

import type { Origin } from "@/lib/api";

// Each section keeps one hue across the graph and the panels, so a glance tells you what kind of thing a dot is.
const SECTION_HUE: Record<string, string> = {
  People: "#6aa6ff", Groups: "#4fd1a5", Events: "#f5b14c", Organizations: "#b48cff",
  Projects: "#ff7aa8", Courses: "#4cc9e6", Code: "#ff8a65", Files: "#a3d65c", Topics: "#e879f9", Places: "#facc15",
  Trips: "#38bdf8", Work: "#f97316", Hobbies: "#84cc16",
};

/** A section's hue: a fixed one for known sections, otherwise a stable hue from its name (sections come from the data,
 *  so a new one like "Clubs" still gets a consistent, distinct color). Comma syntax, which three.js also parses. */
export function sectionHue(section: string | null | undefined): string | undefined {
  if (!section) return undefined;
  if (SECTION_HUE[section]) return SECTION_HUE[section];
  let h = 0;
  for (const ch of section) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return `hsl(${h % 360}, 65%, 60%)`;
}

// The section a node's type belongs to, for nodes that arrive without one (a search result, a node opened from the
// panel, a summary's highlight).
const TYPE_SECTION: Record<string, string> = {
  Person: "People", Thread: "Groups", Event: "Events", Organization: "Organizations",
  Topic: "Topics", File: "Files", Folder: "Files", Project: "Projects", Course: "Courses", Repo: "Code", Place: "Places",
};

export function sectionOf(node: { type: string; category?: string | null }): string | undefined {
  return node.category ?? TYPE_SECTION[node.type];
}

/** A node's dot in the page: its section's hue, or the theme's muted grey when it has no section. */
export function nodeColor(node: { type: string; category?: string | null }): string {
  return sectionHue(sectionOf(node)) ?? "var(--muted)";
}

/** The theme's colors as globals.css defines them, for drawing outside CSS (the WebGL graph). Read again whenever
 *  the theme changes. */
export function themeColors() {
  const css = getComputedStyle(document.documentElement);
  const token = (name: string) => css.getPropertyValue(name).trim();
  return {
    bg: token("--bg"), ink: token("--ink"), muted: token("--muted"), line: token("--line"), accent: token("--accent"),
    spoke: token("--graph-spoke"), structure: token("--graph-structure"), tie: token("--graph-tie"),
    flow: token("--graph-flow"),
  };
}
export type ThemeColors = ReturnType<typeof themeColors>;

/** What to call a node's type in the UI (the stored type names are internal). */
const TYPE_LABEL: Record<string, string> = {
  Person: "Person", Thread: "Conversation", Message: "Message", Event: "Event", Organization: "Organization",
  Project: "Project", Place: "Place", File: "File", Folder: "Folder", Repo: "Repository", Course: "Course",
  Topic: "Topic", Commitment: "Commitment", Decision: "Decision",
};

/** A node's type in words; a conversation the thread flags mark as a group (`props.group`) is a group chat. */
export function typeLabel(type: string, props?: Record<string, unknown>) {
  if (type === "Thread") return props?.group === true ? "Group chat" : "Conversation";
  return TYPE_LABEL[type] ?? type;
}

/** What a link of each type says, read from its source to its destination ("Ana is part of Atlas"). */
const RELATION: Record<string, string> = {
  CORRESPONDS: "corresponds with", PART_OF: "is part of", INVOLVED_IN: "is involved in", RELATED_TO: "is related to",
  ATTENDED: "attended", MENTIONS: "mentions", ABOUT: "is about", INTRODUCED: "was introduced to", MEMBER_OF: "is a member of",
  WORKED_AT: "worked at", SENT: "sent", RECEIVED: "was received by", IN_THREAD: "is in", REPLIES_TO: "replied to",
  AUTHORED: "authored", SAME_AS: "is the same as",
};

export function relationLabel(type: string) {
  return RELATION[type] ?? type.toLowerCase().replaceAll("_", " ");
}

/** A link the API describes: its type, the words it gives when the type alone would say it wrong ("studied at" for a
 *  degree), and who made an introduction. */
type Described = {
  type: string; relation: string | null; introducer: { name: string } | null;
  src_name: string | null; dst_name: string | null;
};

/** A link as a sentence in three parts, subject, verb and object ("Ana Ames", "is part of", "Atlas"), read from its
 *  source to its destination. An introduction is said of whoever made it ("Ruth Adeyemi", "introduced", "Owen Brandt
 *  and Mira Castellanos"): its two ends were introduced to each other. */
export function linkSentence(l: Described): [string, string, string] {
  if (l.type === "INTRODUCED" && l.introducer) return [l.introducer.name, "introduced", `${l.src_name} and ${l.dst_name}`];
  return [l.src_name ?? "", l.relation ?? relationLabel(l.type), l.dst_name ?? ""];
}

const LINE = 24; // characters a label's line holds before it breaks between words
const LONE = /^[·•:;,/|&+–—-]$/; // a separator standing alone between words ("Lisbon · Jan-Mar 2025")
const PHONE = /^\+?\d[\d\s()-]{6,}$/;

/** `words` on at most `lines` lines of LINE characters (a single longer word stands alone), the most even way, never
 *  broken beside a lone separator; null when they need more lines. */
function wrapIn(words: string[], lines: number): string[] | null {
  const text = words.join(" ");
  if (text.length <= LINE || words.length === 1) return [text];
  if (lines <= 1) return null;
  let best: string[] | null = null;
  let widest = Infinity;
  for (let i = 1; i < words.length; i++) {
    if (LONE.test(words[i - 1]) || LONE.test(words[i])) continue;
    const head = words.slice(0, i).join(" ");
    if (head.length > LINE && i > 1) break;
    const rest = wrapIn(words.slice(i), lines - 1);
    if (!rest) continue;
    const width = Math.max(head.length, ...rest.map((l) => l.length));
    if (width < widest) {
      best = [head, ...rest];
      widest = width;
    }
  }
  return best;
}

/** `words` on the fewest lines they fit, up to `max`; null when they need more. */
function wrap(words: string[], max: number): string[] | null {
  for (let n = 1; n <= max; n++) {
    const lines = wrapIn(words, n);
    if (lines) return lines;
  }
  return null;
}

/** A node's name as its label on the graph: whole, broken between words onto up to `max` lines. Only a name too long
 *  for that is shortened: first by what it says in parentheses, then by its last words, ending in "…" (never after a
 *  separator). `suffix` (what the node is, when another on screen has the same name) is never cut. A phone number
 *  stays whole. */
export function labelText(name: string, max = 2, suffix = ""): string {
  const split = (s: string) => s.split(/\s+/).filter(Boolean);
  const tail = split(suffix);
  if (PHONE.test(name.trim())) return [name.trim(), ...tail].join(" ");
  let words = split(name);
  let lines = wrap([...words, ...tail], max);
  if (!lines) {
    const bare = split(name.replace(/\s*\([^)]*\)/g, " "));
    if (bare.length) {
      words = bare;
      lines = wrap([...words, ...tail], max);
    }
  }
  for (let n = words.length - 1; !lines && n > 0; n--) {
    const kept = words.slice(0, n);
    while (kept.length > 1 && LONE.test(kept[kept.length - 1])) kept.pop();
    kept[kept.length - 1] = `${kept[kept.length - 1].replace(/[·•:;,/|&+–—-]+$/, "")}…`;
    lines = wrap([...kept, ...tail], max);
  }
  return (lines ?? [[...words, ...tail].join(" ")]).join("\n");
}

/** What a node is, in a word, to tell it from another with the same name. */
const KIND_WORD: Record<string, string> = {
  Person: "person", Thread: "conversation", Event: "event", Organization: "organization", Project: "project",
  File: "file", Folder: "folder", Place: "place", Topic: "topic", Message: "message",
};

/** What tells a node from another of the same name: what it is ("event", "folder"), or for a person where their
 *  address is ("northwind.example.com"), or what kind of identity it is. */
function telling(n: { type: string; key?: string | null }): string {
  const key = n.key ?? "";
  if (n.type === "Person") {
    if (key.includes("@")) return key.slice(key.indexOf("@") + 1);
    if (key.startsWith("linkedin:")) return "LinkedIn";
    if (key.startsWith("github:")) return "GitHub";
    if (PHONE.test(key)) return "phone";
  }
  return KIND_WORD[n.type] ?? n.type.toLowerCase();
}

/** Each node's label (`labelText`, on up to `max` lines), saying what tells it apart when another of `nodes` has the
 *  same label: "CS 452 Distributed Systems · event" beside "… · folder", "Alex Chen · northwind.example.com" beside
 *  "Alex Chen · lakeshore.example.edu". */
export function labelTexts(nodes: { id: number; name: string; type: string; key?: string | null }[],
  max = 2): Map<number, string> {
  const plain = new Map(nodes.map((n) => [n.id, labelText(n.name, max)]));
  const count = new Map<string, number>();
  for (const t of plain.values()) count.set(t, (count.get(t) ?? 0) + 1);
  return new Map(nodes.map((n) => {
    const t = plain.get(n.id)!;
    return [n.id, count.get(t)! > 1 ? labelText(n.name, max, `· ${telling(n)}`) : t];
  }));
}

/** The line under a search result's name: for a person, what tells them apart from a namesake ("Northwind Robotics"),
 *  then what Jump to says of it ("179 messages with you"). */
export function thingLine(t: { detail?: string | null; context: string }) {
  return [t.detail, t.context].filter(Boolean).join(" · ");
}

/** Who added a link, which they can take out again: "you", or the agent's name; null for a link read from your data
 *  or inferred. */
export function addedBy(origin: Origin): string | null {
  if (origin === "user") return "you";
  return origin.startsWith("agent:") ? origin.slice("agent:".length) : null;
}
