# Igneous UI tour: captures for the poster

All images are in this folder. Work files are in `../work/`: the Playwright scripts (`lib.js`, `c01-open.js` to `c07-more.js`), the text of every panel I captured (`panel-*.txt`), the page texts (`search-*.txt`, `sources.txt`, `ask-*.txt`, `reader-*.txt`) and the logs (`log-*.json`, `api.log`, `web.log`).

## How these were made

- **Stack.** The API ran on :8123 (`uv run uvicorn igneous.main:app --port 8123`, without `--reload`) against `igneous_persona` with `IGNEOUS_LLM_SOURCES=email,fs,takeout,gcal,linkedin,ai_chats,vcard`, `IGNEOUS_LOCAL_SOURCES_MODEL_ENABLED=true`, `IGNEOUS_TIMEZONE=America/New_York` and `IGNEOUS_WEB_URL=http://localhost:3123`. There was no Bedrock key in the environment and none saved. The web app ran with `npx next dev -p 3123` and `NEXT_PUBLIC_API_URL=http://localhost:8123`. Both servers are stopped now.
- **Browser.** Playwright headless Chromium at 1920×1200 CSS px with `deviceScaleFactor: 2`, so every full frame is **3840×2400**. The timezone was America/New_York and the locale en-US. WebGL is drawn in software (SwiftShader).
- **Waits.** A graph frame was taken only after every node had moved less than 0.02 units for 2 s, plus 2.2 s for the camera. This took about 15–20 s after each change in this software renderer.
- **Next.js badge.** The development badge ("N", bottom left) belongs to the dev server, not the app. CSS injected into my browser only hides it. Nothing else on the pages was altered.
- **Clicks.** Every node and line in the final set was clicked with the real mouse, and each click was checked: the panel opened on the intended node or link. The later runs (10–29 and 61–72) also hovered first, until the graph's own hover card named the target. None needed the fallback of calling the graph's click handler directly.
- **Framed variants.** The shots named `…-framed`, and 13, 14 and 30, were turned and zoomed after the click so the opened node's labels overlap less. A script turned the camera about the opened node through the dev-only `window.__fg` hook, which is what a drag-rotate does, and the zoom used mouse-wheel notches. The force layout is random on every load, so a re-run gives a different arrangement with the same content.
- **Panel strips.** The `…-panel-full.png` files are the whole details panel in one image: 768 px wide, which is the 384-px panel at 2x. I made the window tall enough to show the whole panel and captured only the panel.
- **Read-only.** I never pressed Rebuild, Sync, or any correction or Open-file button, and I did not run `npm run walkthrough`, because it makes a correction and then undoes it. The only POST was one `/ask`, which answered "model not set up" without calling a model.
  - The persona database was identical before and after: nodes 4683, edges 12433, overrides 0, edge_verdicts 26, jobs 2 with the same checksum, research 0, source_items 4472, canonical 40, llm_cache 0, graph_version 1.
  - `git status` is clean. `next dev` regenerated the git-ignored `web/next-env.d.ts`; I restored it byte for byte (md5 checked). It also created the git-ignored cache `web/.next/dev/`, which I left. `rm -rf web/.next/dev` removes it.
- **Re-running.** Start the two servers as above. Then, from `../work/`, run `NODE_PATH=/home/user/igneous/web/node_modules node c03-explorer.js lakeshore northwind lisbon lisboncentre dana why priya`. The other scripts take step names in the same way.

### Print scale (applies to every frame below)

- **Full frames.** A 3840-px frame printed 20 in wide is 192 px/in:
  - panel body text (14 CSS px) ≈ 10.5 pt
  - panel small text (12 px) ≈ 9 pt, and 11-px text ≈ 8 pt
  - source badges (10 px) ≈ 7.5 pt
  - graph labels ≈ 14–22 pt in the default frames, and 25–35 pt for the opened node in the framed ones
- **Smaller frames.** Printed 10 in wide, halve all of these. Panel text then becomes unreadable from a normal viewing distance, and only the graph labels survive.
- **Panel strips.** Printed 4 in wide, they keep the 20-in sizes.
- **Hairball risk.** None of the 3D frames is a hairball: they show 21 to 40 nodes. Their problem is label collisions, noted per frame.

## Best candidates (my picks)

- **Opening graph:** 05 (dark) or 06 (light), the opening view zoomed out so nothing is clipped. 64 is dark with Mira selected, so every first-ring node is named.
- **A trip and who went:** 20 or 61 (light), 65 or 66 (dark): the Lisbon trip centred, with Dana, Sofia and Rafael linked.
- **Evidence:** 25 (light) or 67 (dark), the Why panel for Dana ↔ Lisbon trip. 62 is the cited introduction email in the record reader.
- **Identity:** 23, Dana's "Also known as (3)".
- **Your profile:** 38 (light), 64 (dark).
- **Structure:** 09 (Lakeshore's classes, framed); 14 (Heron under the internship, with its people in the panel).
- **Search:** 51 (filter chips read from the question); 50 (reader over results).
- **Sources:** 55 (persona entry), 57 (Takeout steps), 56 (Build + Hosted model).

---

## 1. Graph: the opening view (Mira Castellanos)

**01-graph-open-light.png**
- **Shows.** The Graph page at `/`, light theme, default camera after the layout settled.
  - The status reads "Centred on Mira Castellanos, 21 on the graph". The pill top-left says "Centred on Mira Castellanos", and the hint bottom-left says "Click a dot to open it · drag to rotate · scroll to zoom · bigger dots are closer to the centre".
  - **Labelled:** Mira Castellanos (black centre), Northwind Robotics, Lakeshore University, CS 481, "Iceland ·", Tidepool, Priya Raman, Dana Kimura, Theo Marsh, Lakeshore climbing, Harborline capstone, Lakeshore CS '26, Sofia Lindgren, Rafael Ortiz.
  - **Unlabelled spheres:** Harbor Street Coffee (big purple, right), Elena Castellanos (big blue, right), Leah Goldberg, Jordan Pike, Northwind software, Iceland ring road 2026, and Alex Chen, hidden behind Mira's sphere.
- **Reproduce.** Open http://localhost:3123/ and wait about 20 s.
- **Print.** Labels ≈ 14–20 pt, and the view is clean. But this default frame clips: Lakeshore University's sphere sits under the search bar, CS 481 touches the top edge, and "Sofia Lindgren"/"Rafael Ortiz" overlap each other at the bottom. Use 06 instead.

**02-graph-open-light-5s-later.png**
- **Shows.** The same view 5 s later. The maximum node drift between the two shots was 0.0 px, so the layout is stable.
- **Print.** As 01.

**03-graph-open-dark.png**, **04-graph-open-dark-5s-later.png**
- **Shows.** The same view after pressing the "Dark" toggle (top right; its accessible name is "Switch to Dark mode"). The background, fog and labels switch, and the positions do not move (0.0 px drift, and again between the two dark shots). The toggle then reads "Light".
- **Print.** Higher contrast than light, and the spheres read better. Same clipping as 01.

**05-graph-open-dark-zoomed-out.png**, **06-graph-open-light-zoomed-out.png**
- **Shows.** The same view after five mouse-wheel notches out: the whole graph fits with a margin.
- **Reproduce.** As 01, then scroll out five notches over the graph.
- **Print.** **Best opening frames.** Labels ≈ 14–18 pt at 20 in. Overlaps remain: "Sofia Lindgren" over "Rafael Ortiz", and "Harborline capstone" over "Lakeshore CS '26".

## 2. The demo doc's explorer table, in order

### Click Lakeshore University

**07-lakeshore-clicked.png**
- **Shows.** Mira's graph (28 on the graph) after clicking the Lakeshore University sphere. The node is ringed, and its 7 classes come in around it: CS 341, CS 362, CS 375, CS 452, ENVS 210, PHIL 220, STAT 315. CS 481 was already linked. Everything else is dimmed grey.
- **Panel.** "Organization · Lakeshore University".
  - Summary: "Lakeshore University is an organization with 17 people linked to it. The most involved are Ruth Adeyemi, Martin Kowalski, Kevin Osei."
  - Top connections · People: Ruth Adeyemi, Martin Kowalski, Kevin Osei, Sofia Lindgren, Ella Novak, Mira Castellanos, Leah Goldberg and Dana Kimura, each "Involved", with a Why button.
  - Briefing: "Brief me calls the hosted model, which isn't set up." with a "Set up the hosted model" link. Then "Hide their connections" (pressed) and "+ Connect to…".
  - Sources: Dana Kimura, 2026-10-30 · Dana Kimura, 2026-10-29 · Lakeshore climbing, 2026-10-27 · "Service alert: Route 4 Harbor detour" · "Fares from $99: this month's deals from Port Avalon" · Rafael Ortiz, 2026-10-25 · Show more.
- **Reproduce.** Open `/`, wait, scroll out five notches, and click the purple Lakeshore University sphere. The classes arrive in about 2 s; the layout settles in about 20 s.
- **Print.** The class cluster is small, and its labels collide (PHIL 220, STAT 315, CS 452, CS 375). Prefer 09.

**08-lakeshore-panel-full.png**
- **Shows.** The whole Lakeshore panel (1373 CSS px tall).
- **Print.** Fine as a narrow strip.

**09-lakeshore-clicked-framed.png**
- **Shows.** The same as 07 after turning and zooming: CS 375, CS 341, CS 362, ENVS 210, PHIL 220, CS 452, STAT 315 and CS 481 fan out around Lakeshore University.
- **Print.** Good frame. Class labels ≈ 18 pt. "CS 341" and "CS 362" still touch, and there are big grey out-of-focus spheres bottom-left.

### Click Northwind Robotics (both roles, the hiring, Heron)

**10-northwind-clicked.png**
- **Shows.** Mira's graph (30 on the graph) after clicking Northwind Robotics. It brings in both roles from LinkedIn, Software Engineer and Software Engineering Intern (orange, the "Work" hue). It also brings in the Northwind folder, Owen Brandt, Jonah Feld, "Northwind offer letter 2024.pdf", northwind-interview-prep.md, onboarding-notes.md and wavelink-parser-design.md.
- **Panel.** "Organization · Northwind Robotics".
  - Summary: "Northwind Robotics is an organization with 7 people linked to it. The most involved are Priya Raman, Jonah Feld, Alex Chen."
  - People: Priya Raman, Jonah Feld, Alex Chen, Owen Brandt, Lucia Moretti, Mira Castellanos and Victor Alvarez, each "Involved".
  - Briefing note as in 07.
  - Sources: "Re: Welcome back (full-time)" and "Welcome back (full-time)" (Email, Jun 29, 2026), Priya Raman 2026-05-29, Northwind software 2026-05-29 (Google Chat).
- **Reproduce.** As 07, but click the purple Northwind Robotics sphere.
- **Print.** The new cluster lands at the top, partly under the search bar, and its labels collide. Prefer 12.

**11-northwind-panel-full.png**
- **Shows.** The whole panel (1329 px).

**12-northwind-clicked-framed.png**
- **Shows.** The same, turned and zoomed.
- **Print.** Better, but these labels still overlap: "Northwind offer" with "wavelink-parser-design.md" and "Software Engineer"; "Owen Brandt" with "Jonah Feld"; "Northwind Robotics" with "Software Engineering" and "northwind-interview-prep.md". This is a busy frame and only fair for a poster.

**13-intern-role-clicked.png**
- **Shows.** The next click, on the Software Engineering Intern sphere: Heron hangs off it (its label is truncated to "Heron ·").
- **Panel.** "Project · Software Engineering Intern · Rename"; "Your role at Northwind Robotics, Jan 2025 – May 2026".
  - Summary: "Software Engineering Intern is your role at Northwind Robotics, **Dec 2024 to Apr 2026**. Under it: Heron · May-Jul 2025." See Problems A4.
  - Briefing note; People (0): "No one shows up in two or more of its items."; Items (0): "No messages or files mention it yet."
  - Sources: "LinkedIn profile: Mira Castellanos"; Fix this project: Hide, Merge with… (not pressed).
- **Print.** A clean, sparse frame. Its main interest is the date mismatch.

**14-heron-clicked.png**
- **Shows.** The next click, on Heron. On the graph Heron links to heron-field-trial-log.md, "Heron field" (the trials' schedule and wrap-up threads), "Heron trial" (trial 4: depth readings drifting) and "Software Engineering" (the role).
- **Panel.** "Project · Heron · May-Jul 2025 · Rename"; "May – Jul 2025"; "Also known as Heron field trials · May-Jul 2025".
  - Summary: "…a project with 4 people linked to it. The most involved are Owen Brandt, Priya Raman, Jonah Feld."
  - People (4): Alex Chen 17 items, Jonah Feld 15, Priya Raman 10, Owen Brandt 3.
  - Events (1): Heron field trials, Jun 9, 2025.
  - Items (22): heron-field-trial-log.md (Local files, Jul 3, 2025), "Re: Heron field trials: wrap-up", Northwind software chats (Jun 20–27, 2025), depth-kalman.py, "Kalman filter for noisy depth sensor (chatgpt, 2025-06-18)", and four "Heron trial 4: depth readings drifting" emails.
- **Reproduce.** `/` → zoom out → click Northwind Robotics → click the orange Software Engineering Intern → click the pink Heron.
- **Print.** Good, readable frame. Note that the four colleagues are listed in the panel but get no line from Heron on the graph (Problems B4).

**15-heron-panel-full.png**
- **Shows.** The whole Heron panel (2632 px).

### Click the Lisbon trip (who went: Dana, Sofia, Rafael)

**16-lisbon-clicked.png**
- **Shows.** The Lisbon trip is not on Mira's opening graph, so I first clicked Dana Kimura (which brings in "Lisbon ·"), then the pink Lisbon sphere. On the graph it links to Dana, "Lisbon spring break" (chat), "Spring break: Lisbon?", "Lisbon photos", "Lisbon expenses: who owes what", "Lisbon budget", itinerary.md, "Tasks: Lisbon trip" and expenses.xlsx.
- **Panel.** "Project · Lisbon · Jan-Mar 2025 · Rename"; "Jan – Mar 2025"; "Also known as Lisbon spring break · Jan-Sep 2025".
  - Summary: "…a project with 3 people linked to it. The most involved are Dana Kimura, Rafael Ortiz, Sofia Lindgren. It shows up in conversations such as "Lisbon spring break"."
  - **People (3): Dana Kimura 23 items, Sofia Lindgren 22, Rafael Ortiz 21.** Theo is not on it.
  - Group chats (1): Lisbon spring break.
  - Events (2): Lisbon spring break (Mar 8, 2025); Flight AT 215 LIS-PAV (Mar 15, 2025).
  - Items (35): "Re: Lisbon expenses: who owes what" (Email, Mar 20, 2025), "Lisbon spring break, 2025-03-20" (Google Chat), "Tasks: Lisbon trip" (Google Tasks), expenses.xlsx (in its folder · Local files), "Re: Lisbon photos" (Mar 19), "Lisbon photos" (Mar 18), and the chat days Mar 8–15. Nothing is later than Mar 20, 2025.
- **Reproduce.** `/` → zoom out → click Dana Kimura → wait → click the pink "Lisbon ·" sphere.
- **Print.** The cluster is cramped and the labels collide. Use 18 or, better, 20/61.

**17-lisbon-panel-full.png**
- **Shows.** The whole trip panel, records and evidence included (3240 px).
- **Print.** Good tall strip.

**18-lisbon-clicked-framed.png**
- **Shows.** As 16, turned and zoomed.
- **Print.** Readable labels at 18–30 pt. "Lisbon spring" overlaps "Lisbon photos", and "Spring break:" ends in a dangling colon.

**19-search-lisbon-dropdown.png**
- **Shows.** "Lisbon" typed in the top bar. The dropdown lists, in this order:
  - Projects: "Lisbon · Jan-Mar 2025" (Projects · 3 people)
  - Groups: "Lisbon spring break" (Group conversation · 4 people)
  - Files: "Lisbon 2025" (Folder)
  - Events: "Lisbon spring break" (Events · 3 people)
  - **Groups again:** "Lisbon budget" (2 people), "Lisbon expenses: who owes what", "Lisbon photos"
  - Places: Lisbon Airport
  - "Search messages for "Lisbon""
- **Print.** **Don't use.** It has a blank rectangle under the dropdown where the graph isn't drawn (Problems F1).

**20-lisbon-centred.png**
- **Shows.** The result of picking "Lisbon · Jan-Mar 2025" in that dropdown: the graph re-centres on the trip. The pill reads "Centred on Lisbon · Jan-Mar 2025 · Back to Mira".
  - The trip (black centre) links to all three travellers, **Dana Kimura, Sofia Lindgren and Rafael Ortiz**, and to its chats, tasks and files.
  - The panel is the same as 16.
- **Reproduce.** On `/`, type "Lisbon" in the top bar and click the first option.
- **Print.** **Strong frame.** "Sofia Lindgren" is clipped by the panel edge, and "Spring break:" overlaps "Lisbon budget".

### Click Dana Kimura (one person, four identities)

**21-dana-clicked.png**
- **Shows.** Mira's graph (28) after clicking Dana. Her expansion: Greg Ferris, "Lisbon ·", "Lisbon spring" (event), "Iceland Ring Road" (event), "Iceland photos", "Iceland: packing" (list and driving plan), "Move-out, 418" (Linden Ave unit 2).
- **Panel.** "Person · Dana Kimura · dkimura@lakeshore.example.edu".
  - Summary: "Dana Kimura appears in 510 messages, from Aug 2024 to Oct 2026. They talk most with you (510), Sofia Lindgren (32), Rafael Ortiz (28). Their busiest group conversation is "Lisbon spring break". They are associated with Lakeshore University."
  - Top connections:
    - People: Mira 510 (last Oct 2026), Sofia 32, Rafael 28, Theo Marsh 21, Greg Ferris 8.
    - Groups: Lisbon spring break 18, Iceland ring road 2026 14, Spring break: Lisbon? 4, Heater in unit 2 3.
    - Organizations: Lakeshore University ("From their email address or contact card"), Great Lakes Water Trust ("From their LinkedIn").
    - Events: Dinner at Ama's, Iceland Ring Road, Lisbon spring break.
  - **What you talk about**, Lately: "due · half · rent" (58 conversations · Aug 19, 2024 – Oct 30, 2026 · 5 lately), "arroz con pollo", "water samples · clean · creek", "bed · package · sign", "oat milk · eggs · groceries", "movie night · boats · pick", "and 3 more topics".
  - What you talk about, Earlier: "presentation", "basil · control · plants", "Lakes Water Trust · interview", "Iceland · graduation trip · Ama", "dishes · swear", "Linden Ave unit · lease · Greg", "and 7 more topics".
  - Then Briefing, Hide their connections, + Connect to…, Same person as…, Also known as (3), Sources.
- **Print.** The graph cluster is crowded ("Iceland: packing" over "Dana Kimura", "Move-out, 418" over "Iceland: packing"). The panel is the interesting part.

**22-dana-panel-full.png**
- **Shows.** The whole Dana panel (2873 px).
- **Print.** **Good strip:** topics and Also known as in one image.

**23-dana-also-known-as.png**
- **Shows.** The panel scrolled to **"Also known as (3)"**: "+14405550123", "dana.kimura@inbox.example.net" and "LinkedIn profile dana-kimura-wq41", each with "Not the same person" (not pressed). Her school address is under her name at the top. This is the doc's "one person, four identities".
- **Print.** Good. The identity rows are 12-px text (≈ 9 pt at 20 in).

### Click a line between two nodes ("Why?"): Dana ↔ Lisbon trip

**24-link-hover-dana-lisbon.png**
- **Shows.** Hovering the line from Dana to the trip shows a small card: "**Dana Kimura and Lisbon ·** / Click to see why". Note the truncated name.
- **Reproduce.** As 21, then hover the line from Dana to the pink "Lisbon ·" sphere.
- **Print.** The card is tiny (≈ 9 pt at 20 in). Not a poster frame.

**25-why-dana-lisbon.png**
- **Shows.** The click on that line opens "**Why Dana Kimura and Lisbon · Jan-Mar 2025 are connected**".
  - Under "Why they're linked": "**Dana Kimura is involved in Lisbon · Jan-Mar 2025**", with the reason "in the group chat where it was planned (17 days)".
  - Five cited emails, each with View:
    - "Re: Lisbon expenses: who owes what" (Mar 20, 2025: "Sent! Thanks for keeping track.")
    - "Re: Lisbon photos" (Mar 19: "Crying at the fado one. Thank you!")
    - "Lisbon photos" (Mar 18: "Shared album with all the Lisbon photos:…")
    - "Invitation: Lisbon spring break @ Sat Mar 8 - Sat Mar 15, 2025" (Mar 1)
    - "Lisbon budget" (Feb 12: "Made a budget for Lisbon: flights $638, guesthouse…")
  - Then "This is wrong" (not pressed).
- **Print.** **Strong frame.** The panel text is ≈ 9–10.5 pt at 20 in, which is fine up close.

**26-why-dana-lisbon-panel-full.png**
- **Shows.** The Why panel alone (it fits the viewport).

### Search a new centre: Priya Raman

**27-search-priya-dropdown.png**
- **Shows.** "Priya Raman" typed in the top bar. The dropdown: People → "Priya Raman · 221 messages with you"; then "Search messages for "Priya Raman"".
- **Print.** Default (clipped) camera behind the dropdown.

**28-priya-centred.png**
- **Shows.** Enter re-centres the graph (URL `/?seed=229`), and the pill reads "**Centred on Priya Raman · Back to Mira**". 14 nodes: Northwind Robotics, Alex Chen, Jonah Feld, Owen Brandt, Northwind software, Heron · May-Jul 2025, three Heron threads, Tidepool, Northwind · Dec-Jan 2025, "Interview: Mira Castellanos / Northwind", and "Northwind standup (remote)". Mira herself is not drawn.
- **Panel.** "Person · Priya Raman · priya@northwind.example.com".
  - Summary: "…appears in 221 messages, from Jan 2025 to May 2026. They talk most with you (221), Alex Chen (163), Jonah Feld (159)…"
  - Topics, Earlier only: "design doc · perfect · time", "design review · notes · dead-letter topic", "stuck · whiteboard · week", "two weeks first · on-call rotation · shadow", "test assumes UTC · classic · timezone", "city demo · nervous", "and 16 more topics".
  - Also known as (2): +14405550162 and LinkedIn profile priya-raman-5d2e.
- **Print.** The labels around Priya collide heavily ("Heron field" over "Priya Raman", "Owen Brandt" over "Heron field"). Only fair.

**29-priya-panel-full.png**
- **Shows.** The whole Priya panel (2348 px).

## 3. Node panels: a class, Tidepool, topics, your profile

**30-cs452-clicked.png**
- **Shows.** `/` → Lakeshore University → CS 452, turned for legibility. CS 452 links to lab4-design.md, "Tasks: Fall 2025", raft-notes.md, notes, Mira_Castellanos_Resume.docx, the "CS 452 Raft team" chat, Alex Chen, and **three labels that read just "CS 452"**. Among them are an event and a folder, both named "CS 452 Distributed Systems".
- **Panel.** "Project · CS 452 · Aug-Feb 2026 · Rename"; "Aug 2025 – Feb 2026".
  - Summary: "…a project with 2 people linked to it. The most involved are Jordan Pike, Alex Chen. It shows up in conversations such as "CS 452 Raft team"."
  - People (2): Jordan Pike 18 items, Alex Chen 16.
  - Group chats (1): CS 452 Raft team.
  - Events (1): CS 452 Distributed Systems, Aug 26, 2025.
  - Items (34): Mira_Castellanos_Resume.docx (Feb 11, 2026), "Re: CS 452 recommendation letter" (Jan 21, 2026), "CS 452 recommendation letter", "CS 452 Raft team, 2025-12-11", "Tasks: Fall 2025", "CS 452 final project demo slot" and others.
- **Print.** Fair. The repeated "CS 452" labels are confusing.

**31-cs452-panel-full.png**
- **Shows.** The whole CS 452 panel (3170 px).

**32-tidepool-clicked.png**
- **Shows.** `/` → click Tidepool. On the graph it links to tidepool (the repository folder), Hannah Brooks, "Tidepool pilot" (for the 2026 beach season), Mira_Castellanos_Resume.docx, README.md, "Tasks: Tidepool" and CHANGELOG.md.
- **Panel.** "Project · Tidepool · Rename"; "Feb 2025 – Oct 2026".
  - Summary: "Tidepool is a project with 2 people linked to it. The most involved are Rafael Ortiz, Hannah Brooks."
  - People (2): Rafael Ortiz 62 items, Hannah Brooks 10.
  - Events (1): "Port Avalon Civic Hack Night: Tidepool demo", Nov 6, 2025.
  - Items (90): mostly "Rafael Ortiz, 2026-xx-xx · mentions Tidepool · Google Chat"; also city-pilot-2026.md (Sep 15, 2026) and two "Re: Tidepool pilot for the 2026 beach season" emails (Sep 14, 2026).
- **Print.** Good frame. Rafael, its main person, has no line to it on the graph (Problems B4).

**33-tidepool-panel-full.png**
- **Shows.** The whole Tidepool panel (3044 px).

**34-rafael-topics-open.png**
- **Shows.** `/` → click Rafael Ortiz, with the panel scrolled to "**What you talk about**" and the first topic opened.
  - Lately: "**tidepool · night · queue**" (61 conversations · Feb 8, 2025 – Oct 21, 2026 · 8 lately). It opens to "Part of Tidepool" and "In Tidepool pilot for the 2026 beach season", then five records:
    - Rafael Ortiz, 2026-10-21: "[18:24] Mira Castellanos: Tidepool v0.3 SMS is live…"
    - 2026-10-16: "Hannah wants a direct feed…"
    - 2026-10-13: "should Tidepool text at night?…"
    - 2026-09-24
    - 2026-09-22: "Tidepool sent its first real…"
  - Then "Show more of it". The remaining Lately topics: "half · reading", "interview · week · round", "birthday", "debugging · game · watching", "lunch · union", "and 6 more topics".
  - Earlier: "checks · poller · alert rules", "demo · transit · design review", "exam room · lecture hall · worst case".
  - The graph shows Rafael's expansion. "Lakeshore climbing" and "Lakeshore CS '26" each appear **twice**, and two threads (the capstone team and the design-review feedback) are both labelled "CS 481", besides the CS 481 class itself (Problems D5).
- **Print.** The panel half is a good "what you talk about" frame. The graph half is messy.

**35-rafael-panel-full.png**
- **Shows.** The whole Rafael panel (3233 px).

**36-mira-panel.png**
- **Shows.** `/` → click Mira herself. Every first-ring node is now named.
- **Panel.** "Person · Mira Castellanos".
  - Summary: "You appear in 1,733 messages, from Aug 2024 to Oct 2026. You talk most with Dana Kimura (510), Rafael Ortiz (506), Priya Raman (221). Your busiest group conversation is "Northwind software". You are associated with Lakeshore University."
  - Top connections:
    - People: Dana 510, Rafael 506, Priya 221, Jordan Pike 205, Leah Goldberg 199, Theo Marsh 188, Owen Brandt 186, Alex Chen 179.
    - Groups: Northwind software 154, Lakeshore CS '26 153, Lakeshore climbing 68, Harborline capstone 20.
    - Organizations: Lakeshore University and Northwind Robotics, both "From your resume or LinkedIn".
- **Print.** Good. Overlaps: "Northwind Robotics" over "Northwind software" and "Alex Chen"; "Iceland ring" over "Dana Kimura"; "Leah Goldberg" over "Jordan Pike"; "Sofia Lindgren" over "Rafael Ortiz".

**37-mira-panel-full.png**
- **Shows.** The whole of Mira's panel.

**38-mira-your-profile.png**
- **Shows.** The same, with the panel scrolled to "**Your profile**" (WHERE YOU WORKED AND STUDIED):
  - **Northwind Robotics:**
    - "Software Engineer · since Jul 2026 · from your LinkedIn" ("Wavelink telemetry pipeline for Heron autonomous sampling boats and mooring buoys.")
    - "Software Engineering Intern · Jan 2025 – May 2026 · from your LinkedIn" ("Part-time during the school year, full-time in summer 2025. Protobuf packet parser, Heron depth filtering, alert rules.")
  - **Harbor Street Coffee:** "Barista · Sep 2022 – Aug 2024 · from your LinkedIn".
  - **Lakeshore University:** "Bachelor of Science - BS, Computer Science · Jan 2022 – Dec 2026 · from your LinkedIn".
  - YOUR PROJECTS: "Tidepool · Feb 2025 – Oct 2026". READ FROM: "LinkedIn profile: Mira Castellanos".
  - Below: Show their connections on the graph, + Connect to…, Same person as…, and "Also known as (1): mcastellanos@lakeshore.example.e|du · Not the same person" (the address wraps mid-word).
- **Print.** **Good frame** for "the backbone comes from your resume/LinkedIn".

## 4. Why panels and paths

**39-why-mira-owen.png**
- **Shows.** Mira's panel → "Why" next to Owen Brandt. The heading is "Why Mira Castellanos and Owen Brandt are connected", followed by "174 messages together across 8 conversations".
  - Under "Why they're linked": "**Owen Brandt introduced Mira Castellanos**", with "Inferred from who wrote to whom, and when. Not checked yet." The evidence is the email "Introduction: Mira Castellanos, meet Owen Brandt (…" (Nov 6, 2024), then "This is wrong".
  - Latest messages together: Northwind software chats, May 15–29, 2026.
  - Conversations:
    - "Northwind software" (154 together, 5 people in it · Jan 21, 2025 – May 29, 2026 · Google Chat)
    - "Coffee next week?" (5 · Nov 7 – 14, 2024 · Email)
    - "Northwind: part-time offer" (4, 3 people · Dec 5 – 12, 2024)
    - "Full-time offer" (3 · Mar 9 – 16, 2026)
    - "Moving my shift to Monday"
    - …
- **Print.** Good evidence frame, but the first card's sentence is wrong (Problems A1).

**40-why-mira-owen-panel-full.png**
- **Shows.** The whole panel (1816 px).

**41-link-hover-mira-tidepool.png**
- **Shows.** The opening graph, hovering the Mira–Tidepool line: "Mira Castellanos and Tidepool / Click to see why".

**42-why-mira-tidepool-path.png**
- **Shows.** The click on that line opens "Why Mira Castellanos and Tidepool are connected". Under "How they're linked" is a two-step path:
  1. "Mira Castellanos sent SMS alerts on a budget (chatgpt, 2026-05-10)" ("Straight from your data…")
  2. "SMS alerts on a budget (chatgpt, 2026-05-10) is part of Tidepool" ("Mentions Tidepool. Suggested automatically from shared words and timing. Not checked yet.")

  Each step carries the same AI-chats record card. Then "This is wrong".
- **Print.** Shows the path explanation clearly. The content is weak (Problems B11).

**43-why-mira-tidepool-panel-full.png**
- **Shows.** The panel alone.

**70-why-mira-lakeshore-worked-at.png**
- **Shows.** Mira's panel → Why next to Lakeshore University. It shows two cards, both "**Mira Castellanos worked at Lakeshore University**":
  1. "Your LinkedIn: Bachelor of Science - BS, Computer Science. From your resume or LinkedIn profile." It cites "LinkedIn profile: Mira Castellanos".
  2. "Two-way mail with 15 people at lakeshore.example.edu; your address mcastellanos@lakeshore.example.edu. Suggested from email domains and contact cards. Not checked yet." It cites Dana Kimura 2026-10-30, Dana Kimura 2026-10-29, Lakeshore climbing 2026-10-27, "Service alert: Route 4 Harbor detour" and "Fares from $99: this month's deals from Port Avalon", then "This is wrong".
- **Print.** Not a poster frame. It is evidence for Problems A3 and C1.

**71-why-mira-lakeshore-panel-full.png**
- **Shows.** The panel alone.

**72-why-mira-cs26-received-path.png**
- **Shows.** A click on the line from Mira to the "Lakeshore CS '26" chat opens "Why Mira Castellanos and Lakeshore CS '26 are connected". Under "How they're linked":
  1. "**Lakeshore CS '26, 2024-08-31 received Mira Castellanos**"
  2. "Lakeshore CS '26, 2024-08-31 is in Lakeshore CS '26"

  Both steps cite the same chat-day record ("[14:25] Alex Chen: course registration opens monday at 7am"). Nothing mentions her 153 messages in the chat.
- **Print.** Not a poster frame. It is evidence for Problems A2.

## 5. Hover cards and the record reader

**44-node-hover-dana.png**
- **Shows.** Hovering Dana's sphere on the opening graph shows a small card: "**Dana Kimura** · • People".

**45-node-hover-northwind.png**
- **Shows.** Hovering Northwind Robotics: "**Northwind Robotics** · • Organizations".
- **Print (both).** The cards are tiny (≈ 9 pt at 20 in). Usable only as a cropped inset.

**46-reader-record.png**
- **Shows.** Dana's panel → Sources → View on "Dana Kimura, 2026-10-30". A modal reader over a dimmed page: "Google Chat · Oct 30, 2026 · **Dana Kimura, 2026-10-30**", then "[17:52] Mira Castellanos: landlord says the heater guy comes wednesday / [17:58] **Dana Kimura**: finally", with her name highlighted.
- **Print.** Fine, but the content is trivial.

**62-reader-introduction-email.png**
- **Shows.** Mira → Why next to Owen Brandt → View on the cited email. The reader shows "Email · Nov 6, 2024 · **Introduction: Mira Castellanos, meet Owen Brandt (Northwind Robotics)** · From Ruth Adeyemi · To Mira Castellanos, Owen Brandt". The full body: "Owen, Mira, I'd like to introduce you two. Owen: Mira is a junior in computer science… Mira: Owen was my student about ten years ago and co-founded Northwind Robotics… I think you should talk… Ruth". The Why panel is visible behind it.
- **Print.** **Strong "every link cites its records" frame.** The body text is ≈ 10 pt at 20 in. Note that it contradicts the card text behind it ("Owen Brandt introduced Mira").

**47-search-two-alex-chens.png**
- **Shows.** "Alex Chen" typed in the top bar. The dropdown lists **three** People rows:
  - "Alex Chen · 179 messages with you" (Northwind, alex@northwind… plus LinkedIn alexchen-firmware)
  - "Alex Chen · 178 messages with you" (achen7@lakeshore…)
  - "Alex Chen · Person" (LinkedIn profile alex-chen-a7c21e, not merged)
- **Print.** Shows that the two Alex Chens stay apart, but with a third row and no way to tell them apart (Problems B7).

## 6. Search page

**48-search-lisbon-guesthouse.png** (`/search?q=Lisbon+guesthouse`)
- **Shows.**
  - **People involved** ("Ranked by how much query-relevant material they wrote, were mentioned in, or attended. Open one in the graph."): Mira Castellanos 20 items, Dana Kimura 15, Sofia Lindgren 13, Rafael Ortiz 12, Elena Castellanos 1. Each person has three evidence lines (e.g. "Re: Lisbon · Email · authored / Subject: Re: Lisbon / Casa Lumen Guesthouse, Rua do Vale 14. I'll text when we land.").
  - No filter chips: nothing was read from this query.
- **Reproduce.** Open the URL and wait about 1.8 s.
- **Print.** Clean typography; body ≈ 10.5 pt at 20 in. The excerpts repeat their own titles.

**49-search-lisbon-guesthouse-fullpage.png**
- **Shows.** The full page (2905 CSS px tall). Below "People involved" come the **Results**:
  - "Lisbon" (Email · Mar 3, 2025: "Send me the name of the guesthouse in Lisbon so I can stop worrying. Love, Mom")
  - "Spring break: Lisbon?" (Jan 22, 2025)
  - "**Booking confirmed: Casa Lumen Guesthouse, Lisbon (Mar 9 - Mar 15)**" (Feb 6, 2025)
  - "Lisbon budget" (Feb 12)
  - "Invitation: Lisbon spring break @ Sat Mar 8 - Sat Mar 15, 2025 …" (Mar 1)
  - "Re: Lisbon" (Mar 4)
  - then Google Chat, My Activity, Maps and Tasks hits

  Every hit is marked "lexical + dense".

**50-search-reader-booking.png**
- **Shows.** The booking confirmation opened from the results. The reader shows "Email · Feb 6, 2025 · Booking confirmed: Casa Lumen Guesthouse, Lisbon (Mar 9 - Mar 15) · From Wanderstay · To Mira Castellanos", with "Casa Lumen **Guesthouse**" highlighted, "Rooms: 2 twin rooms, 4 guests", and "Total: EUR 702.00, paid".
- **Print.** Good inset.

**51-search-from-dana-march-2025.png** (`/search?q=from Dana Kimura in March 2025`)
- **Shows.** The chips row reads "Showing records **[From or to Dana Kimura] [Mar 1, 2025 to Mar 31, 2025]** · highlighted: read from your question". Both filters were read from the question.
  - People involved: Mira 25 items, Dana 21, Rafael 7, Sofia 6.
  - Results: Dana Kimura chat days (Mar 21, 2, 26, 7, 3, 16, 29), "Invitation: Lisbon spring break" (Mar 1), and others.
  - The query field shows only "from Dana Kimura in March 2": the box is too narrow for the whole query.
- **Print.** **Good** for "filters read from the question". The chips are 12 px (≈ 9 pt at 20 in).

**52-search-from-dana-march-2025-fullpage.png**
- **Shows.** The full page.

## 7. Sources page

**53-sources.png**
- **Shows.** The top of `/settings`:
  - The title "Sources" and the intro: "Connect an account, upload an export, or point Igneous at something on this computer… Work down the list, then build the graph."
  - The notice box: "This is the synthetic persona's database (igneous_persona), which takes nothing but the persona. To add your own sources, point IGNEOUS_DATABASE_URL at your own database."
  - CONNECTED ACCOUNTS: Gmail ("Not set up · 0 items, last synced Never · Never sent to a hosted model. To allow it, add gmail to IGNEOUS_LLM_SOURCES, then restart the API." · Show setup steps), Google Calendar (Not set up, "Opted in: a hosted model may read it (IGNEOUS_LLM_SOURCES lists gcal)."), Google Contacts, Google Drive, and the start of GitHub.
- **Print.** Readable, but text-heavy.

**54-sources-fullpage.png**
- **Shows.** The whole page (5301 CSS px tall, 3840×10602):
  - Connected accounts: Gmail, Google Calendar, Google Contacts, Google Drive, GitHub and Calendar feeds, all "Not set up".
  - Exports you upload:
    - ChatGPT export: Ready · 221 items imported, last import Dec 2, 2026, 8:30 PM
    - Claude.ai export: Not set up
    - LinkedIn: Ready · 30
    - Google Takeout: Ready · 3,262
    - Contacts export (vCard): Ready · 5
  - On this computer: Messages, Contacts and Claude Code and Codex chats are Not set up; Local files: Ready · 74 items; Apple Notes: Not set up.
  - Demo: Enron demo mailbox (Not set up · 0 items); Synthetic persona (Ready · 4,472 items).
  - Build the graph; Hosted model.
- **Print.** Only as a scaled-down "everything is one page" overview; at poster size the text becomes tiny.

**55-sources-persona-entry.png**
- **Shows.** The Synthetic persona entry, cropped:
  - "**Synthetic persona** • Ready" with the description "Two invented years of Mira Castellanos, a computer science student at the fictional Lakeshore University: her mailbox, Google Takeout (chat, tasks, Meet, Maps, My Activity, Chrome, Calendar), LinkedIn, ChatGPT and contacts (vCard) exports, and a documents folder with her resumes, notes and a git checkout. Generated on this computer from a seed…"
  - "4,472 items, last synced Dec 2, 2026, 8:30 PM", then the green note: "Its records are stored under the sources it came through. A hosted model reads the ones IGNEOUS_LLM_SOURCES lists… All of it is opted in."
  - A "Sync now" button (not pressed).
- **Print.** **Good crop.** At 1436 px wide it is crisp printed up to about 7 in.

**56-sources-build-and-model.png**
- **Shows.** Two sections, cropped:
  - "**Build the graph**": the explanation, "Command line: igneous pipeline", "Done. Open the graph.", and the Rebuild button (not pressed).
  - "**Hosted model**": "No Bedrock key is set, so no model is called and Ask and Brief me are unavailable: save one with \`igneous connect bedrock\`, or set AWS_BEARER_TOKEN_BEDROCK in the API's environment. Search and the graph work without it." Then "Opted in: AI chats, Email, Local files, Google Calendar, LinkedIn, My Activity, Google Chat, Chrome, Google Maps, Google Meet, Google Tasks, Contacts", and the note on IGNEOUS_LLM_SOURCES and the MCP server.
- **Print.** Good crop.

**57-sources-takeout-setup-steps.png**
- **Shows.** The Google Takeout entry with "Show setup steps" opened (a UI toggle only): "Ready", the long description, "3,262 items imported, last import Dec 2, 2026, 8:30 PM", the green opt-in note (Gemini as ai_chats, calendar as gcal, contacts as vcard), steps 1–5 ("Go to takeout.google.com and click Deselect all." … "Download every zip…"), and "Command line: igneous import takeout ~/Downloads/takeout-*.zip".
- **Print.** **Good** "setup lives in the UI" crop.

**60-sources-model-section-from-ask.png**
- **Shows.** Where Ask's "Set up the hosted model" link lands (`/settings#model`): the Demo group, Build the graph and Hosted model.

## 8. Ask (no model key)

**58-ask.png**
- **Shows.** `/ask`: "Ask a question in plain language. Answers cite the passages they came from."
  - "Your question" field, the Ask button, and the checkbox "Follow the graph to replies and related messages, and rerank them (turn off to compare with plain search)", which is checked.
  - "Try one of these": "Who's working on Tidepool with me?" / "What have Dana Kimura and I talked about lately?" / "**What did we decide about Iceland · Apr-Jun 2026?**" / "What have Rafael Ortiz and I talked about lately?"

**59-ask-model-not-set-up.png**
- **Shows.** After clicking the first suggestion, about 3 s later a box appears: "**The hosted model isn't set up** — Ask sends the passages it finds to a hosted model, which isn't set up (no Bedrock key: set AWS_BEARER_TOKEN_BEDROCK, or save one with \`igneous connect bedrock\`). Search and the graph work without it." with a "Set up the hosted model" link.
- **Print.** An honest "needs a key" state. It is mostly empty space, so it is not a poster frame unless the poster shows the setup story.

## 9. Brief me (no model key)

**63-brief-me-tidepool-needs-model.png**
- **Shows.** The Briefing section of Tidepool's panel, cropped: "Briefing — Brief me calls the hosted model, which isn't set up. — Set up the hosted model". No "Brief me" button is offered without a key. The link goes to `/settings#model`, which I checked. Every person, organization and project panel shows the same box (07, 10, 13, 14, 16, 21, 28, 30, 32). I could not capture a briefing.

## 10. Dark theme set

The browser here preferred dark, so the app opened dark without the toggle; the toggle itself is shown in 03 and 04.

- **64-dark-mira-selected-profile.png**: as 38, in dark: Mira selected, every first-ring node named, panel at Your profile. **Strong frame.**
- **65-dark-lisbon-centred.png**: as 20, in dark. **Strong frame.**
- **66-dark-lisbon-centred-panel-closed.png**: Lisbon centred, panel closed (× in the panel), one notch out. The graph uses the full width: Lisbon · Jan-Mar 2025, Dana Kimura, Rafael Ortiz, Sofia Lindgren, Spring break:, Lisbon budget, Lisbon photos, Lisbon spring, Lisbon expenses:, Tasks: Lisbon trip, expenses.xlsx, itinerary.md. **Best clean graph-only frame.** Rafael and Sofia overlap at the top right.
- **67-dark-why-dana-lisbon.png**: as 25, in dark.
- **68-dark-search-from-dana.png**: as 51, in dark.
- **69-dark-sources.png**: as 53, in dark.
- **61-lisbon-centred-panel-closed.png**: the light version of 66.

---

## Problems found

### A. Wrong text in the UI (bugs)

1. **An introduction names the wrong introducer** (39, 40, 62). The Why card says "Owen Brandt introduced Mira Castellanos". The email it cites (62) is from Ruth Adeyemi, introducing Owen and Mira to each other.
   - The edge is stored as INTRODUCED from Owen to Mira, with the introducer in `props.introducer` (Ruth, node 147). The card renders "source + verb + target", so it never names the introducer.
   - The other two introductions have the same shape: Hannah Brooks→Mira (introducer Priya Raman) and Ama Boateng→Mira (introducer Dana Kimura). They would read "Hannah Brooks introduced Mira Castellanos" and "Ama Boateng introduced Mira Castellanos". I did not capture these two.
   - The demo doc says Ruth introduced Mira to Owen, Priya to Hannah, and Dana to Ama.
2. **"received" reads backwards in paths** (72). "Lakeshore CS '26, 2024-08-31 received Mira Castellanos": RECEIVED links run from message to person, and the card reads source "received" target. It should read "Mira Castellanos received …".
3. **"worked at" for a degree** (70, 71). "Mira Castellanos worked at Lakeshore University", twice. The first card's own evidence is "Your LinkedIn: Bachelor of Science - BS, Computer Science". The second is derived from her email domain, so a school is shown as an employer.
4. **Role dates off by one month in the summary** (13). The header says "Your role at Northwind Robotics, Jan 2025 – May 2026", but the sentence right below says "…your role at Northwind Robotics, Dec 2024 to Apr 2026".
   - The stored dates are 2025-01-01 and 2026-05-01. The server-side summary (`api/igneous/graph/summary.py`, `_month`) treats a date with no time as UTC midnight and converts it to America/New_York, which lands on the previous day and month. The web header formats the same dates in UTC, which is correct.
   - The demo doc says January 2025 to May 2026.
5. **Truncated labels end in stray punctuation** (01–36, 61–67). The graph cuts any name over 18 characters to its first two words, so the fallback names keep only their separator:
   - "Iceland ·", "Lisbon ·", "Heron ·", "Spring break:", "Lisbon expenses:"
   - "Software Engineering" (Intern), "Harbor Street" (Coffee), "Iceland ring", "Lisbon spring", "Heron field", "Heron trial", "Tidepool pilot", "Move-out, 418"

   The line hover card is cut the same way: "Dana Kimura and Lisbon ·" (24). An event and a folder, both named "CS 452 Distributed Systems", show as "CS 452" (30), as does any "CS 452 …" thread name, and "CS 481 capstone team: Harborline" and "CS 481 design review feedback" both show as "CS 481" (34).
6. **Literal backticks** around "\`igneous connect bedrock\`" in Ask's notice (59) and in the Sources page's Hosted model section (56, 60).
7. **Message counts disagree between panels.** Mira's top connections say Owen Brandt "186 messages together" (36). The Why panel for the same pair says "174 messages together across 8 conversations" (39).
   - The API shows the same kind of gap for Dana: 510 on the panels, against 486 in her Why panel with Mira. I did not capture Dana's.
8. **Small oddities.**
   - Mira's own panel offers "Not the same person" next to her own school address (38, 64), and the address wraps mid-word ("…example.e / du").
   - Lakeshore's and Northwind's panels list "Mira Castellanos · Involved", with a Why button, among their people (07, 10).
   - The Lisbon search dropdown shows the "Groups" heading twice, split by Files and Events (19).
   - Two-person email threads are called "Group conversation · 2 people" ("Lisbon budget", "Lisbon photos", "Lisbon expenses: who owes what") (19).
   - One topic label drops a word: "Lakes Water Trust · interview" (for Great Lakes Water Trust) (21, 22).

### B. Differences from docs/final-demo.md

1. **Every thread has its no-model fallback name**: "Lisbon · Jan-Mar 2025", "CS 452 · Aug-Feb 2026", "Heron · May-Jul 2025", "Iceland · Apr-Jun 2026", "Northwind · Dec-Jan 2025", "CS 481 · Jan-May 2026", and so on. The doc's table says "Lisbon trip" and "CS 452".
   - This database was built without the model: `llm_cache` is empty. The doc's "If something goes wrong" section covers this, but every graph frame on the poster carries these names, and they reach the Ask suggestions too ("What did we decide about Iceland · Apr-Jun 2026?", 58).
   - Some ranges are misleading:
     - "Northwind · Dec-Jan 2025" covers records from Nov 6, 2024 to Feb 25, 2025.
     - "CS 452 · Aug-Feb 2026" is a fall-2025 class. Its span is stretched to Feb 2026 by the resume (Feb 11, 2026) and the "CS 452 recommendation letter" emails (Jan 2026).
2. **"Click the Lisbon trip" can't be done as written.** The trip is not on Mira's opening graph: its 21 nodes include the Iceland trip but not Lisbon. It appears only after clicking Dana, Sofia or Rafael, or by searching "Lisbon", which re-centres the graph. The doc lists the Lisbon step before Dana.
3. **Northwind.** Both roles appear, as the doc says. But the hiring thread "Northwind · Dec-Jan 2025" is not among what clicking Northwind shows. That thread holds the introduction, the part-time offer, the interview invitation and the first-week emails.
   - The company directly shows the offer letter, interview prep, onboarding notes and wavelink parser design, the Northwind folder, Owen Brandt and Jonah Feld.
   - In the database, both roles are PART_OF that hiring thread (profile stage). The thread does appear on Priya's graph (28).
4. **People already on screen get no line to a trip or project they belong to.**
   - Lisbon, opened from Dana (16, 18): the panel lists Dana, Sofia and Rafael, but only Dana is linked on the graph.
   - Heron (14): the panel lists Alex Chen, Jonah Feld, Priya Raman and Owen Brandt; none is linked to it.
   - Tidepool (32): Rafael Ortiz, its main person with 62 items, isn't linked; Hannah Brooks is.

   The expansion adds lines only to nodes not yet on screen. The Lisbon-centred view (20, 61, 65, 66) does link all three travellers, so the "who went" picture works only there.
5. **Lakeshore shows 8 of the 9 classes placed under it.** ENVS 410 · Aug-Dec 2025 has a PART_OF link to Lakeshore University ("a class you took while at Lakeshore University") but is cut from what the click shows (`earned_cut` in traversal.py). All the classes the doc names (CS 341 through CS 481) do appear.
6. **The Dana ↔ Lisbon Why card doesn't say who made the link** (25, 26, 67). The doc says the Why panel shows the kind of link, who made it (a rule, the AI checker, or you), its reason and the records.
   - When a link has a reason, the card shows the reason ("in the group chat where it was planned (17 days)", lowercase, with no period) instead of the "how" sentence ("Suggested automatically from shared words and timing."). So nothing on this card says rule, checker or you.
   - The reason also names the group chat, but all five cited records are emails. None is from the "Lisbon spring break" Google Chat.
7. **"The two Alex Chens stay two people," but search shows three** (47). One is the Northwind engineer, with 179 messages. One is the classmate's school address, with 178. The third is a bare "Alex Chen · Person": the classmate's LinkedIn profile, which wasn't merged. The rows give no school, company or address to tell them apart.
8. **Sources page: the mailbox has no count of its own** (53–55). The doc says the persona's records came through the exports and Local files "each ready with its count, and through a mailbox".
   - The 880 mailbox emails are counted only in the Synthetic persona total. The entry for that source id, "Enron demo mailbox", reads "Not set up · 0 items, last synced Never" while also saying "Opted in".
   - The per-entry counts add up to 3,592 (221 + 30 + 3,262 + 5 + 74) of the persona's 4,472.
   - Google Calendar shows 0 items, although 641 calendar events are stored under its id (they came through Takeout, as the Takeout entry explains).
9. **The first ring isn't only "her life now."** Harbor Street Coffee, a barista job that ended in Aug 2024, is in the first ring with strength 0.9, as big as Lakeshore University. It is also unlabelled in the opening view (01–06).
10. **Your profile has no resume** (38, 64). "Read from" lists only the LinkedIn profile, because without the model the resumes aren't read. The degree shows "Jan 2022 – Dec 2026": LinkedIn gives only the years 2022–2026, so the months are invented, and it contradicts the persona (Aug 2024 to graduation in May 2026). It also implies she is still studying today (Dec 2026).
11. **The Why panel for Mira's own project is weak** (42, 43). It explains Mira ↔ Tidepool through a single ChatGPT conversation ("SMS alerts on a budget (chatgpt, 2026-05-10)", "Not checked yet"). It doesn't mention her resume or LinkedIn, which is where "Your projects: Tidepool" comes from.

### C. Evidence and data quality

1. **Unrelated records cited for the school.** The derived "worked at Lakeshore University" link (70, 71) cites "Service alert: Route 4 Harbor detour" (a transit alert), "Fares from $99: this month's deals from Port Avalon" (an airline newsletter) and three personal chats, as evidence of "two-way mail with 15 people at lakeshore.example.edu". Lakeshore's own Sources list (07, 08) shows the same records. Newsletters are never nodes, but they are cited here.
2. **Keyword-triple topic names.** Without the model, topics are named by keyword triples: "due · half · rent", "bed · package · sign", "test assumes UTC · classic · timezone", "two weeks first · on-call rotation · shadow". They are readable but odd on a poster (21, 28, 34).
3. **Repeated synthetic exchanges.** The persona repeats exchanges word for word on different days, which shows in the captures:
   - "the plants are thriving / the basil is out of control" on Mar 21 and Mar 26, 2025 (51, 52)
   - "flashing boat 2 at 3, Wavelink will see a reboot" on May 18 and May 25, 2026 (39, 40)
4. **Search excerpt formatting** (48, 49). Excerpts in Search's "People involved" repeat the record title as their first line ("Subject: Re: Lisbon"), and calendar excerpts show raw timestamps ("When: 2025-03-08 18:40:00-05:00…").

### D. Legibility of the 3D view

1. **The opening camera clips at 1920×1200** (01–04, 19, 27, 47). CS 481's sphere sits on the canvas's top edge (y ≈ 49 CSS px), Lakeshore University (y ≈ 65) is under the search bar, and the "Sofia Lindgren"/"Rafael Ortiz" labels reach the bottom edge. Five wheel notches out fixes it (05, 06).
2. **Labels overlap** in every frame:
   - "Sofia Lindgren" and "Rafael Ortiz": their spheres nearly coincide.
   - "Leah Goldberg" and "Jordan Pike".
   - "Harborline capstone" and "Lakeshore CS '26".
   - "Northwind Robotics" over "Northwind software" and "Alex Chen". Alex Chen's sphere sits behind Mira's.
   - Every expansion cluster.

   No frame is a hairball; the edges are thin and few. Grey out-of-focus spheres in the foreground sometimes cover part of the frame.
3. **Big spheres without names.** In the opening view, Harbor Street Coffee (one of the three biggest nodes), Elena Castellanos, Leah Goldberg, Jordan Pike, Alex Chen, Northwind software and Iceland ring road 2026 are named only on hover. Selecting Mira names them all (36, 64).
4. **Tight clusters after a click.** The default camera after a click (07, 10, 16) leaves the new nodes as a small, tight cluster with colliding labels. The framed variants (09, 12, 18) are better, but that needs a manual drag and zoom.
5. **Duplicate nodes after Rafael.** After clicking Rafael (34), "Lakeshore climbing" and "Lakeshore CS '26" each appear twice: once as the group chat, once as a same-named Project node from the entities stage. With the truncation, three nodes on that graph read "CS 481": the class and two of its threads.

### E. Speed and console

1. **Ask is slow to say it can't answer.** It takes a question and works about 3.0 s (POST /ask; it retrieves and reranks first) before saying the model isn't set up. Brief me says so up front, with no button, from what `GET /sources` already reports (`configured: false`).
2. **Graph settling is slow here.** Each change took about 15–20 s to settle in this software-WebGL browser; the status line updated in about 2 s. This environment is not representative of a GPU browser.
   - The API was fast: /graph/view ≤ 17 ms, /graph/expand ≤ 125 ms, node summary ≤ 367 ms, /graph/explain ≤ 446 ms, /search ≤ 123 ms, /experts ≤ 112 ms.
   - The first page load took about 8 s while the dev server compiled.
3. **No console errors.** No run logged a console error, warning or uncaught exception, apart from SwiftShader's "GPU stall due to ReadPixels" driver notes, which web/README.md says to ignore. There were no failed requests and no 4xx or 5xx responses from the app.

### F. Capture artifacts (not app behaviour, as far as I can tell)

1. **Blank region in 19** (Lisbon dropdown). The graph isn't drawn in a rectangle below the long, scrollable dropdown, and the labels are cut ("Lakeshore climbin", "re CS '26"). It happened in both tries. The short dropdowns (27, 47) don't show it. It is probably a headless/software compositing artifact; check in a real browser before using 19.
2. **Hidden dev badge.** The Next.js development badge is hidden in all captures (see "How these were made").

### G. What I could not capture, and why

- **A real Brief me briefing or research trace, or a cited Ask answer.** Both need a Bedrock key. None is set, and I pressed nothing that calls a model.
- **Model-named threads ("Lisbon trip", "CS 452") and the checker's verdicts with reasons.** These need the model and a Rebuild, and Rebuild was off-limits.
- **Corrections** ("This is wrong" and its Undo, "+ Connect to…", "Same person as…", Remove, Rename, Hide, Merge). These write to the database, so they were off-limits. The buttons are visible in many frames, unpressed.
- **"Links to check."** It never appears: there are 0 suggestions without the model.
- **`npm run walkthrough`.** Not run, because it makes a correction (and undoes it), which writes to the database.
