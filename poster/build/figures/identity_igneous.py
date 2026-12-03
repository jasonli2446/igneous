"""The identity figure's numbers that need Igneous's own functions, computed read-only. Run from the API directory:

    cd <the repo>/api && uv run --offline python <the poster>/build/figures/identity_igneous.py

Writes <poster2>/build/data/identity_igneous.json. Every session is read-only twice over: the engine is rebuilt so each
connection starts with default_transaction_read_only=on (asserted below), and every session sets its transaction
READ ONLY (igneous.db._read_only). No model calls, no writes, no pipeline.
"""
import json
import sys
from pathlib import Path

from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from paths import API  # noqa: E402

sys.path.insert(0, str(API / "eval"))  # er_labels, persona_eval

from igneous import db, when  # noqa: E402
from igneous.config import settings  # noqa: E402
from igneous.graph import resolve  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "data" / "identity_igneous.json"


def use(name: str) -> None:
    """Point SessionLocal at database `name`, read-only: every connection defaults to read-only transactions and
    every session sets READ ONLY when it begins."""
    url = make_url(settings.database_url).set(database=name)
    db.engine.dispose()
    db.engine = create_engine(url, pool_pre_ping=True, connect_args={
        "options": f"-c TimeZone={when.name()} -c default_transaction_read_only=on"})
    db.SessionLocal.configure(bind=db.engine)
    with db.SessionLocal() as s:
        assert s.execute(text("SHOW default_transaction_read_only")).scalar() == "on"
        assert s.execute(text("SELECT current_database()")).scalar() == name


event.listen(db.SessionLocal, "after_begin", db._read_only)  # every session's transaction READ ONLY


def bars() -> list[dict]:
    """resolve.score on two made-up identities with the same name (name similarity 1.0), adding one clue at a time.
    The addresses are invented; only the code's formula is exercised."""
    def p(i, key, peers=()):
        return resolve.P(i, key, "Jane Doe", "jane", "doe", set(peers), {c: 1.0 for c in peers})
    rungs = [
        ("name alone", p(1, "jdoe@north.org"), p(2, "jane.d@south.org")),
        ("+ same mail domain", p(1, "jdoe@north.org"), p(2, "jane.d@north.org")),
        ("+ same user name before the @", p(1, "jane.doe@north.org"), p(2, "jane.doe@south.org")),
        ("+ rare correspondents in common (weight 3, Jaccard 1.0)",
         p(1, "jdoe@north.org", (10, 11, 12)), p(2, "jane.d@south.org", (10, 11, 12))),
        ("phone (no mail of its own), exact name", p(1, "+15550100"), p(2, "jdoe@north.org")),
        ("LinkedIn profile (no mail of its own), exact name", p(1, "linkedin:jane-doe"), p(2, "jdoe@north.org")),
    ]
    out = []
    for label, a, b in rungs:
        sc, f = resolve.score(a, b)
        out.append({"rung": label, "a": a.key, "b": b.key, "score": sc, "features": f,
                    "source": "igneous.graph.resolve.score (code at 597dd3f), on invented identities"})
    # The minimum the correspondents clue needs for its 0.85: weight >= SHARED_FULL (3.0) and Jaccard >= 0.15
    a = resolve.P(1, "jdoe@north.org", "Jane Doe", "jane", "doe", set(range(10, 30)), {c: 1.0 for c in range(10, 30)})
    b = resolve.P(2, "jane.d@south.org", "Jane Doe", "jane", "doe", {10, 11, 12}, {c: 1.0 for c in range(10, 30)})
    sc, f = resolve.score(a, b)
    out.append({"rung": "+ correspondents at the edge: weight 3.0, Jaccard 0.15", "a": a.key, "b": b.key,
                "score": sc, "features": f, "source": "resolve.score, invented identities"})
    return out


def er_scores(rows=None) -> dict:
    import er_labels

    report = er_labels.score(rows=rows)
    pick = {}
    for r in report["results"]:
        if r["subset"] in ("present",) and r["decision"] in ("clusters", "same name", "pairs >= 0.5"):
            pick[r["decision"]] = {k: r[k] for k in ("pairs", "precision", "recall", "f1", "tp", "fp", "fn")}
    return {"labels": report["labels"], "pairs_labeled": report["pairs_labeled"],
            "pairs_not_in_database": report["pairs_not_in_database"], "present": pick,
            "all_results": report["results"]}


def smith_replay() -> dict:
    """The six mailboxes' Smith identities: the stored SAME_AS links among them and the clusters, and the clustering
    step replayed (refresh_canonical's order and its first-name check, `_agree`) to show why the bridge is refused."""
    keys = ["m..smith@enron.com", "mark.smith@enron.com", "smith.mark@enron.com", "mike.smith@enron.com",
            "mickey.smith@enron.com", "michael.smith@enron.com"]
    with db.read_only_session() as s:
        nodes = {r.key: r for r in s.execute(text("""
            SELECT n.id, n.key, n.name, n.props, COALESCE(c.canonical_id, n.id) AS head
            FROM nodes n LEFT JOIN canonical c ON c.node_id = n.id
            WHERE n.type = 'Person' AND n.key = ANY(:k)"""), {"k": keys})}
        ids = {r.id: k for k, r in nodes.items()}
        edges = s.execute(text("""
            SELECT e.src, e.dst, e.confidence, e.extractor, e.props FROM edges e
            WHERE e.type = 'SAME_AS' AND (e.src = ANY(:i) OR e.dst = ANY(:i))"""), {"i": list(ids)}).all()
    # Every SAME_AS touching these six stays among them (checked: no endpoint outside the six).
    assert all(e.src in ids and e.dst in ids for e in edges)
    own = {k: resolve.own_name(r.name, r.props) for k, r in nodes.items()}

    def readings(k):
        first, last = resolve.split_name(own[k], "")
        rs = {(first, last, False)}
        if resolve.either_order(own[k], k):
            rs.add((last, first, True))
        return {frozenset(rs)} if len(first) > 1 else set()

    order = sorted(edges, key=lambda e: (e.extractor not in resolve.TRUSTED, -(e.confidence or 0),
                                         sorted((ids[e.src], ids[e.dst])), e.extractor))
    cluster = {k: {k} for k in keys}
    firsts = {k: readings(k) for k in keys}
    root = {k: k for k in keys}
    steps = []
    for e in order:
        a, b = ids[e.src], ids[e.dst]
        ra, rb = root[a], root[b]
        if ra == rb:
            steps.append({"link": [a, b], "score": e.confidence, "outcome": "already one cluster"})
            continue
        clash = [(sorted(x), sorted(y)) for x in firsts[ra] for y in firsts[rb] if not resolve._agree(x, y)]
        if e.extractor not in resolve.TRUSTED and clash:
            steps.append({"link": [a, b], "score": e.confidence, "outcome": "refused",
                          "names_that_cannot_be_one_person": [[list(t) for t in c] for c in clash[:2]],
                          "cluster_a": sorted(cluster[ra]), "cluster_b": sorted(cluster[rb])})
            continue
        steps.append({"link": [a, b], "score": e.confidence, "outcome": "joined"})
        cluster[rb] |= cluster.pop(ra)
        firsts[rb] |= firsts.pop(ra)
        for k in cluster[rb]:
            root[k] = rb
    return {
        "identities": {k: {"name": r.name, "own_name": own[k], "head": ids.get(r.head, r.head)}
                       for k, r in nodes.items()},
        "links": [{"a": ids[e.src], "b": ids[e.dst], "score": e.confidence, "extractor": e.extractor,
                   "features": e.props} for e in edges],
        "replay": steps,
        "source": "nodes, canonical, edges (SAME_AS) in igneous_eval_poster, read-only; replay of "
                  "resolve.refresh_canonical's union order and _agree check (code at 597dd3f)",
    }


def alex_chen() -> dict:
    """The persona's Alex Chen identities: the bearers resolve counts for the name, and every candidate pair among
    them with the score candidates() gives (after its rule for identities with no mail of their own)."""
    with db.read_only_session() as s:
        people = resolve.load(s)
        holders = resolve.bearers(people).get(("alex", "chen"), {})
        by_id = {p.id: p for p in people}

        def kind(p):
            return "LinkedIn profile" if p.key.startswith("linkedin:") else "address" if p.is_email else "phone"
        bearer_list = [{"identities": sorted(kind(by_id[i]) for i in ids)} for ids in holders.values()]
        pairs = []
        for a, b, sc, f in resolve.candidates(s):
            if (a.first, a.last) == ("alex", "chen") and (b.first, b.last) == ("alex", "chen"):
                pairs.append({"a": kind(a), "b": kind(b), "a_id": a.id, "b_id": b.id, "score": sc,
                              "ambiguous_name": bool(f.get("ambiguous_name")), "exact_name": f.get("exact_name"),
                              "same_domain": f.get("same_domain"), "shared_peers": f.get("shared_peers")})
        heads = dict(s.execute(text("""SELECT n.id, COALESCE(c.canonical_id, n.id) FROM nodes n
            LEFT JOIN canonical c ON c.node_id = n.id WHERE n.type = 'Person' AND n.name = 'Alex Chen'""")).all())
        er = s.execute(text("""
            SELECT count(*) AS links,
                   count(*) FILTER (WHERE a.key NOT LIKE '%@%' OR b.key NOT LIKE '%@%') AS mail_less_side,
                   count(*) FILTER (WHERE round(confidence::numeric, 3) = 0.8) AS at_080
            FROM edges e JOIN nodes a ON a.id = e.src JOIN nodes b ON b.id = e.dst
            WHERE e.type = 'SAME_AS' AND e.extractor = 'er'""")).one()
    return {"bearers": bearer_list, "n_bearers": len(holders), "pairs": pairs,
            "clusters": {str(i): h for i, h in heads.items()},
            "er_links": {"links": er.links, "with_a_side_with_no_mail": er.mail_less_side, "at_0.80": er.at_080},
            "source": "resolve.load / resolve.bearers / resolve.candidates on igneous_persona_poster, read-only"}


def main() -> None:
    out = {"bars": bars()}
    use("igneous_eval_poster")
    out["enron"] = {"database": "igneous_eval_poster", "er_labels_score": er_scores(), "smith": smith_replay()}
    use("igneous_persona_poster")
    import persona_eval
    from igneous.persona import load_gold

    out["persona"] = {"database": "igneous_persona_poster",
                      "er_labels_score": er_scores(persona_eval.people_pairs(load_gold("people.json"))),
                      "alex_chen": alex_chen()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, indent=1, default=str))
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
