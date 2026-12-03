"""Data for the `chapters` figure, read-only, from `igneous_persona_poster`.

Run from the repo's api directory:  uv run --offline python <this file> <out.json>
(`chapters.py` runs it for you.) It uses the threads stage's own functions (`igneous.graph.threads`) in a read-only
session, never writes, never calls a model, and records the query or function behind every value it returns.
"""
import datetime as dt
import json
import os
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

DB = "igneous_persona_poster"
os.environ["IGNEOUS_DATABASE_URL"] = f"postgresql+psycopg://igneous:igneous@localhost:5432/{DB}"
os.environ["PGOPTIONS"] = "-c default_transaction_read_only=on"
os.environ["IGNEOUS_LLM_ENABLED"] = "false"
os.environ["IGNEOUS_LLM_SOURCES"] = ""

from sqlalchemy import text  # noqa: E402

from igneous.db import read_only_session  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from paths import REPO  # noqa: E402
from igneous.graph import threads as T  # noqa: E402

TERMS = ["Heron", "Northwind", "Tidepool"]
BIN = dt.timedelta(days=T.BURST_DAYS)


def iso(t):
    return t.isoformat() if t is not None else None


def term_units(items):
    """burst_candidates' own counting, kept: term -> unit -> the first record of that unit naming the term, and
    term -> every record naming it."""
    by_term, recs = defaultdict(dict), defaultdict(list)
    for it in items:
        title = "" if it.source in T.CHATS else it.title
        unit = T._unit(it)
        for t in sorted(set(T._terms(title)) | set(T._terms(it.body[:1500]))):
            recs[t].append(it)
            first = by_term[t].get(unit)
            if first is None or (it.occurred_at, it.id) < (first.occurred_at, first.id):
                by_term[t][unit] = it
    return by_term, recs


def densest(its):
    """The 60-day window holding the most things (ties: the earliest), slid exactly as `_bursts` slides it."""
    best, lo, inside = None, 0, Counter()
    for hi in range(len(its)):
        inside[its[hi].source] += 1
        while its[hi].occurred_at - its[lo].occurred_at > BIN:
            inside[its[lo].source] -= 1
            if not inside[its[lo].source]:
                del inside[its[lo].source]
            lo += 1
        n = hi - lo + 1
        if best is None or n > best[0]:
            best = (n, lo, hi)
    return best


def main(out_path):
    commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True).stdout.strip()
    with read_only_session() as s:
        ro = s.execute(text("select current_setting('transaction_read_only')")).scalar()
        assert ro == "on", ro
        SQL = {}

        def q(sql, key=None, **kw):
            if key:
                SQL[key] = " ".join(sql.split())
            return s.execute(text(sql), kw).all()

        items = T._items(s)
        units_all = len({T._unit(it) for it in items})
        cap = max(T.MAX_DF * units_all, T.BACKGROUND_FLOOR)
        by_term, recs = term_units(items)

        # The stage's own candidates, to confirm which terms burst (pure: reads Person names only).
        cands = T.candidates(s, items)
        cand_terms = [{"terms": c["terms"], "start": iso(c["start"]), "end": iso(c["end"]), "items": len(c["items"]),
                       "sources": len(c["sources"])} for c in cands]

        terms = {}
        for term in TERMS:
            its = T._by_time(list(by_term[term].values()))
            span = max(1.0, (its[-1].occurred_at - its[0].occurred_at).total_seconds() / 86400)
            bg = len(its) / span * T.BURST_DAYS
            bursts = []
            for lo, hi in T._bursts(its):
                win = its[lo:hi + 1]
                bursts.append({"lo": lo, "hi": hi, "start": iso(win[0].occurred_at), "end": iso(win[-1].occurred_at),
                               "n": len(win), "sources": dict(Counter(r.source for r in win))})
            n, lo, hi = densest(its)
            win = its[lo:hi + 1]
            best = {"lo": lo, "hi": hi, "start": iso(win[0].occurred_at), "end": iso(win[-1].occurred_at), "n": n,
                    "sources": dict(Counter(r.source for r in win))}
            # 60-day bins anchored at the densest window's first thing: that bin holds exactly the window's things.
            t0 = its[lo].occurred_at
            bins = defaultdict(list)
            for i, r in enumerate(its):
                k = (r.occurred_at - t0) // BIN
                bins[k].append(i)
            bin_list = [{"k": k, "start": iso(t0 + k * BIN), "end": iso(t0 + (k + 1) * BIN), "things": idx}
                        for k, idx in sorted(bins.items())]
            anchor = next(b for b in bin_list if b["k"] == 0)
            assert sorted(anchor["things"]) == list(range(lo, hi + 1)), (term, anchor["things"], lo, hi)
            # Things that are one thing made of many records (a repeating event, copies of one email).
            per_unit = defaultdict(list)
            for r in recs[term]:
                per_unit[T._unit(r)].append(r)
            repeating = []
            for u, rs in per_unit.items():
                if len(rs) > 1:
                    rs = T._by_time(rs)
                    repeating.append({"unit": list(u), "records": len(rs), "source": dict(Counter(r.source for r in rs)),
                                      "title": rs[0].title, "first": iso(rs[0].occurred_at), "last": iso(rs[-1].occurred_at),
                                      "weekdays": sorted({r.occurred_at.strftime("%a") for r in rs})})
            repeating.sort(key=lambda d: -d["records"])
            terms[term] = {
                "records": len(recs[term]),
                "record_dates": [iso(r.occurred_at) for r in T._by_time(recs[term])],
                "record_sources": [r.source for r in T._by_time(recs[term])],
                "things": [{"i": i, "date": iso(r.occurred_at), "source": r.source, "record_id": r.id,
                            "unit": list(T._unit(r))} for i, r in enumerate(its)],
                "first": iso(its[0].occurred_at), "last": iso(its[-1].occurred_at),
                "span_days": span, "background_per_60d": bg, "three_x": 3 * bg, "half": 0.5 * len(its),
                "bursts": bursts, "densest": best, "bins": bin_list, "repeating": repeating,
                "candidate": [c for c in cand_terms if term in c["terms"]],
            }

        registry = [dict(r._mapping) for r in q(key="registry", sql="""
            SELECT key, name, origin, status, anchor, anchor_name, pinned, span_start::text, span_end::text
            FROM thread_registry WHERE status = 'active' AND origin <> 'entities' ORDER BY key""")]
        projects = [dict(r._mapping) for r in q(key="projects", sql="""
            SELECT p.id, p.key, p.name, p.props->>'start' AS start, p.props->>'end' AS end,
                   (p.props->>'records')::int AS records, p.props->>'named_from' AS named_from,
                   (p.props->>'org')::bigint AS org, p.props->>'org_why' AS org_why
            FROM nodes p WHERE p.type = 'Project' AND p.props->>'derived' = 'threads' ORDER BY p.key""")]
        orgs = {r.id: r.name for r in q("SELECT id, name FROM nodes WHERE type = 'Organization'", "organizations")}
        part_of = [dict(r._mapping) for r in q(key="placements", sql="""
            SELECT s.key AS child_key, s.name AS child, d.key AS parent_key, d.name AS parent, e.extractor,
                   e.props->>'why' AS why
            FROM edges e JOIN nodes s ON s.id = e.src JOIN nodes d ON d.id = e.dst
            WHERE e.type = 'PART_OF' AND s.type = 'Project' AND d.type = 'Project'
              AND e.extractor IN ('backbone', 'profile') ORDER BY d.key, s.key""")]
        records_total = q("SELECT count(*) FROM source_items", "records")[0][0]
        record_types = q("SELECT count(DISTINCT source) FROM source_items", "record_types")[0][0]
        llm_cache = q("SELECT count(*) FROM llm_cache", "llm_cache")[0][0]
        linkedin_projects = [r[0] for r in q(key="linkedin_projects", sql="""
            SELECT jsonb_array_elements(raw_meta->'projects')->>'name' FROM source_items
            WHERE source = 'linkedin' AND raw_meta ? 'projects'""")]

    # Placement groups: under an org's chapter (directly, or through a role under it), the org's own chapter, or none.
    parent = {p["child_key"]: p for p in part_of}
    org_thread = {p["key"]: orgs.get(p["org"]) for p in projects if p["org"]}

    def group(key):
        seen, k = [], key
        while k in parent:
            seen.append(parent[k]["parent"])
            k = parent[k]["parent_key"]
        if k != key and k.startswith("backbone:org:"):
            return next(p["parent"] for p in part_of if p["parent_key"] == k), seen
        if k in org_thread:
            return org_thread[k], seen
        return None, seen

    origin = {r["key"]: r for r in registry}
    chapters = []
    for p in projects:
        g, path = group(p["key"])
        r = origin[p["key"]]
        chapters.append({**{k: p[k] for k in ("key", "name", "start", "end", "records", "named_from", "org_why")},
                         "origin": r["origin"], "anchor": r["anchor"], "group": g or "on their own",
                         "placed_through": path})

    out = {
        "meta": {"database": DB, "commit": commit, "read_only": ro, "measured": dt.datetime.now(dt.UTC).isoformat(),
                 "records": records_total, "record_types": record_types, "llm_cache_rows": llm_cache,
                 "life_items": len(items), "units": units_all, "background_cap": cap,
                 "constants": {"BURST_DAYS": T.BURST_DAYS, "MIN_SOURCES": T.MIN_SOURCES, "MIN_ITEMS": T.MIN_ITEMS,
                               "MAX_DF": T.MAX_DF, "BACKGROUND_FLOOR": T.BACKGROUND_FLOOR},
                 "linkedin_projects": linkedin_projects},
        "provenance": {
            "things": "igneous.graph.threads._items/_unit/_terms/_by_time on a read-only session: a term's things are "
                      "the first record of each unit naming it in its title (not a chat day's) or first 1,500 body "
                      "characters, exactly as burst_candidates counts them",
            "bursts": "igneous.graph.threads._bursts(its)",
            "densest": "the same sliding 60-day window as _bursts, keeping the window with the most things",
            "background": "len(its) / span_days * BURST_DAYS, as in _bursts; three_x = 3 * background",
            "candidates": "igneous.graph.threads.candidates(s, _items(s))",
            "registry": "SELECT ... FROM thread_registry WHERE status = 'active' AND origin <> 'entities'",
            "projects": "SELECT props start/end/records ... FROM nodes WHERE type = 'Project' AND props->>'derived' = "
                        "'threads'",
            "placements": "SELECT ... FROM edges WHERE type = 'PART_OF' AND extractor IN ('backbone','profile') "
                          "between Projects; an org's own chapter is the Project whose props.org names it",
            "dataset": "SELECT count(*) FROM source_items; SELECT count(DISTINCT source) FROM source_items; "
                       "SELECT count(*) FROM llm_cache",
            "linkedin_projects": "raw_meta->'projects' of the linkedin source_item",
        },
        "sql": SQL,
        "candidates": cand_terms,
        "terms": terms,
        "registry": registry,
        "part_of": part_of,
        "chapters": chapters,
    }
    with open(out_path, "w") as f:
        json.dump(out, f, indent=1, default=str)
    print(f"wrote {out_path}: {len(chapters)} chapters; " + ", ".join(
        f"{t} {d['records']} records / {len(d['things'])} things, densest {d['densest']['n']}, 3x {d['three_x']:.1f}"
        for t, d in terms.items()))


if __name__ == "__main__":
    main(sys.argv[1])
