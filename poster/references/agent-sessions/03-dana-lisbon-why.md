# 03-dana-lisbon-why

**Prompt:** Using igneous: why is Dana Kimura connected to the Lisbon trip? Cite the records. Two records is enough.

Session: `claude -p` (Claude Code 2.1.335), MCP servers: igneous (connected), permission mode `default`; run from an empty working directory. Raw stream: `03-dana-lisbon-why.jsonl`.

- Wall time (process start to exit): **67.5 s** (exit code 0)
- Claude Code's own count: duration 64.8 s, of which API 62.3 s; 8 turns; cost $0.31; result subtype `success`
- Igneous tool calls: **6** (find ×2, why_connected ×2, read_item ×2); Claude Code's ToolSearch calls (loading the deferred igneous tool schemas): 1; tool errors: 0
- Time inside igneous tools (tool_use line to tool_result line, as streamed; parallel calls overlap): sum 0.6 s, longest 0.3 s

## Tool calls, in order

### 1. `ToolSearch({"query": "select:mcp__igneous__find,mcp__igneous__why_connected,mcp__igneous__read_item,mcp__igneous__sources"})` — 0.02 s

```
    loaded: ['mcp__igneous__find', 'mcp__igneous__why_connected', 'mcp__igneous__read_item', 'mcp__igneous__sources']
```

### 2. `find({"name": "Dana Kimura"})` — 0.09 s

```
    results: [1]
      - {"node_id": 66, "type": "Person", "category": "People", "context": "510 messages with you", "name": "Dana Kimura"}
```

### 3. `find({"name": "Lisbon"})` — 0.13 s

```
    results: [11]
      - {"node_id": 4682, "type": "Project", "category": "Projects", "context": "Projects · 3 people", "name": "Lisbon · Jan-Mar 2025"}
      - {"node_id": 2838, "type": "Thread", "category": "Groups", "context": "Group conversation · 4 people", "name": "Lisbon spring break"}
      - {"node_id": 1456, "type": "Folder", "category": "Files", "context": "Folder", "name": "Lisbon 2025"}
      - {"node_id": 3300, "type": "Event", "category": "Events", "context": "Events · 3 people", "name": "Lisbon spring break"}
      - {"node_id": 1009, "type": "Thread", "category": "Groups", "context": "Group conversation · 2 people", "name": "Lisbon budget"}
      - {"node_id": 338, "type": "Thread", "category": "Groups", "context": "Group conversation · 2 people", "name": "Lisbon expenses: who owes what"}
      - {"node_id": 333, "type": "Thread", "category": "Groups", "context": "Group conversation · 2 people", "name": "Lisbon photos"}
      - {"node_id": 3527, "type": "Place", "category": "Places", "context": "Places", "name": "Lisbon Airport"}
      - {"node_id": 236, "type": "Thread", "category": "Groups", "context": "Group conversation · 4 people", "name": "Spring break: Lisbon?"}
      - {"node_id": 1876, "type": "File", "category": "Files", "context": "Files", "name": "Tasks: Lisbon trip"}
      - {"node_id": 4156, "type": "File", "category": "Files", "context": "Files", "name": "Saved places: Lisbon 2025"}
```

### 4. `why_connected({"a": 66, "b": 4682})` — 0.25 s

```
    a: {"node_id": 66, "name": "Dana Kimura"}
    b: {"node_id": 4682, "name": "Lisbon · Jan-Mar 2025"}
    messages_shared: 0
    conversations: []
    events: []
    shared: []
    direct_links: [1]
      - {"type": "INVOLVED_IN", "from": {"node_id": 66, "name": "Dana Kimura"}, "to": {"node_id": 4682, "name": "Lisbon · Jan-Mar 2025"}, "made_by": "threads", "origin": "derived", "stated": false, "how": "Suggested automatically from shared words and timing.", "checked": "keep", "reason": "in the group chat where it was planned (17 days)", "evidence": [{"item_id": 185, "source": "email", "title": "Re: Lisbon expenses: who owes what", "date": "2025-03-20", "snippet": "Sent! Thanks for keeping track."}, {"item_id": 183, "source": "email", "title": "Re: Lisbon photos", "date": "2025-03-19", "snippet": "Crying at the fado one. Thank you!"}, {"item_id": 182, "source": "email", "title": "Lisbon photos", "date": "2025-03-18", "snippet": "Shared album with all the Lisbon photos: https://photos.example.com/album/lisbon-2025-7f3a. The Pena Palace panorama turned out great."}, {"item_id": 607, "source": "email", "title": "Invitation: Lisbon spring break @ Sat Mar 8 - Sat Mar 15, 2025 (mcastellanos@lakeshore.example.edu)", "date": "2025-03-01", "snippet": "Dana Kimura has invited you to an event. Lisbon spring break Sat Mar 8, 2025 - Sat Mar 15, 2025 Where: Lisbon, Portugal Flight AT 214 leaves PAV at 6:40pm. Gues"}, {"item_id": 601, "source": "email", "title": "Lisbon budget", "date": "2025-02-12", "snippet": "Made a budget for Lisbon: flights $638, guesthouse EUR 175.50 each, Sintra train EUR 4.60 return, and about EUR 40 a day for food. Mira, can you keep the expens"}]}
    path: null
    corrections: []
```

### 5. `why_connected({"a": 66, "b": 3300})` — 0.06 s

```
    a: {"node_id": 66, "name": "Dana Kimura"}
    b: {"node_id": 3300, "name": "Lisbon spring break"}
    messages_shared: 0
    conversations: []
    events: []
    shared: []
    direct_links: [1]
      - {"type": "ATTENDED", "from": {"node_id": 66, "name": "Dana Kimura"}, "to": {"node_id": 3300, "name": "Lisbon spring break"}, "made_by": "spine", "origin": "stated", "stated": true, "how": "Straight from your data (who sent and received it, or the conversation it's in).", "checked": null, "reason": null, "evidence": [{"item_id": 2957, "source": "gcal", "title": "Lisbon spring break", "date": "2025-03-08", "snippet": "Lisbon"}]}
    path: null
    corrections: []
```

### 6. `read_item({"item_id": 607, "max_chars": 2000})` — 0.02 s

```
    item_id: 607
    source: "email"
    date: "2025-03-01T12:00:00-05:00"
    title: "Invitation: Lisbon spring break @ Sat Mar 8 - Sat Mar 15, 2025 (mcastellanos@lakeshore.example.edu)"
    meta: {"cc": [], "to": [{"name": "Mira Castellanos", "email": "mcastellanos@lakeshore.example.edu"}, {"name": "Sofia Lindgren", "email": "slindgren@lakeshore.example.edu"}, {"name": "Rafael Ortiz", "email": "rortiz@lakeshore.example.edu"}], "from": [{"name": "Dana Kimura", "email": "dkimura@lakeshore.example.edu"}]}
    length: 230
    text: "Dana Kimura has invited you to an event. Lisbon spring break Sat Mar 8, 2025 - Sat Mar 15, 2025 Where: Lisbon, Portugal Flight AT 214 leaves PAV at 6:40pm. Guesthouse: Casa Lumen, Rua do Vale 14. Invitation from Google Calendar "
    more: false
```

### 7. `read_item({"item_id": 601, "max_chars": 2000})` — 0.02 s

```
    item_id: 601
    source: "email"
    date: "2025-02-12T18:30:00-05:00"
    title: "Lisbon budget"
    meta: {"cc": [], "to": [{"name": "Mira Castellanos", "email": "mcastellanos@lakeshore.example.edu"}, {"name": "Sofia Lindgren", "email": "slindgren@lakeshore.example.edu"}, {"name": "Rafael Ortiz", "email": "rortiz@lakeshore.example.edu"}], "from": [{"name": "Dana Kimura", "email": "dkimura@lakeshore.example.edu"}]}
    length: 211
    text: "Made a budget for Lisbon: flights $638, guesthouse EUR 175.50 each, Sintra train EUR 4.60 return, and about EUR 40 a day for food. Mira, can you keep the expenses during the trip? You're the spreadsheet person. "
    more: false
```

## Final answer (verbatim)

Dana Kimura is connected to the Lisbon trip because Dana planned it. Dana sent the group the trip budget and then the calendar invitation for the trip.

**The link:** Dana Kimura (node 66) → *Lisbon · Jan-Mar 2025* (node 4682), type `INVOLVED_IN`. igneous added this link automatically based on shared words and timing; it doesn't come directly from your data. The link was checked and kept. The graph gives the reason as "in the group chat where it was planned (17 days)." Five emails support it, and these two make the case:

1. **item 601, "Lisbon budget" email, Feb 12, 2025.** Dana sent it to Mira Castellanos, Sofia Lindgren and Rafael Ortiz:
   > "Made a budget for Lisbon: flights $638, guesthouse EUR 175.50 each, Sintra train EUR 4.60 return, and about EUR 40 a day for food. Mira, can you keep the expenses during the trip?"

2. **item 607, Google Calendar invitation, Mar 1, 2025.** Dana sent it to the same three people. It invites them to "Lisbon spring break" in Lisbon, Portugal, from Sat Mar 8 to Sat Mar 15, 2025:
   > "Flight AT 214 leaves PAV at 6:40pm. Guesthouse: Casa Lumen, Rua do Vale 14."

A second link comes straight from your calendar: Dana is listed as attending the *Lisbon spring break* event (node 3300, item 2957).

## Check against the database and docs/final-demo.md

**Expect** (docs/final-demo.md, prompt 4 there): `find` ×2 → `why_connected` (the link, its kind, the records, and with
the model the checker's verdict and reason) → `read_item`.

**Path.** `find` ×2, `why_connected` ×2 (the trip, then the trip's calendar event), `read_item` ×2: 6 igneous calls and 1
ToolSearch, as expected plus one extra `why_connected`. Tools took 0.6 s in all; 67.5 s wall (8 turns).

| Claim in the answer | Verdict | Evidence |
|---|---|---|
| Link Dana Kimura (66) → Lisbon · Jan-Mar 2025 (4682), `INVOLVED_IN`, made automatically from shared words and timing, not straight from the data | right | edge 12041: extractor `threads`; why_connected `how`/`origin` |
| **"The link was checked and kept."** | **misleading** | No model ran on this persona (`llm_cache` is empty, no key). The `keep` is the rule's settled verdict for a member of the trip's own group chat (edge props `verified_by: "evidence"`, confidence 1). `why_connected` shows only `checked: "keep"`, so the agent reads it as a check. |
| Reason "in the group chat where it was planned (17 days)"; five emails support it | right | edge 12041 props; the five evidence items 185, 183, 182, 607, 601 |
| Item 601 "Lisbon budget", Feb 12 2025, Dana to Mira, Sofia, Rafael, quote | right | verbatim from item 601 |
| Item 607 calendar invitation, Mar 1 2025, Dana to the same three, Mar 8 to Mar 15, quote | right | verbatim from item 607 |
| Second link: Dana attended the "Lisbon spring break" event (node 3300, item 2957) | right | edge ATTENDED, extractor `spine`; item 2957 lists Dana as organizer and attendee |
| Lead: "connected ... because Dana planned it" | simplified | Dana made the budget (601), found and booked the guesthouse (chat 2323, 2325) and sent the invite (607), but Sofia proposed the trip (125) and Mira booked flights and started the chat (738). The graph's own reason is her membership of the trip's group chat. |

**Missing against Expect:** nothing; the checker's verdict and reason exist only with the model, and here the tool shows
a rule's `keep` that reads like one.

**Tool output worth knowing:** the link's reason names the group chat, but its evidence is five emails, and the two the
agent picked are emails, not chat records. Neither shows her in the group chat; both do show her planning the trip.

**Verdict:** correct, short and exactly on the documented path (67.5 s, 6 calls, both quotes verbatim). One misleading
phrase, "checked and kept", which comes straight from the tool's `checked` field.
