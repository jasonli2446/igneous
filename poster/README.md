# The Igneous poster

The poster for CWRU's Intersections symposium, December 4, 2026: 60 × 40 in, landscape.

- `build/out/poster.pdf` is the print file (vector, every font embedded); `build/out/poster.png` is a preview.
- `build/` is the source:
  - `build.py` places the page, and `content.py` holds every word on the page outside the figures.
  - `figures/` has one script and one SVG per figure. `data/` holds every value each figure draws, with the query or
    function it came from, its database and the commit.
  - `standins/` holds the two images on the page: the CWRU logo, and the app's Why panel for a link the AI checker
    kept, captured from the synthetic student.
  - `verify/` holds the runs behind two panels: Ask graded on the six Enron mailboxes, and following graph links on
    the six mailboxes and on 120,139 emails.
  - `FIGURES.md` is the brief the figures were drawn to.
- `story/STORY.md` derives the story from the code and data. `story/REVIEW.md` is the review that checked every
  claim against them.

## Where the numbers come from

Every number was measured on the synthetic student or on public Enron mail. The code was at commit 597dd3f
(December 3, 2026) unless the data file says otherwise. The repository's history was re-authored that day, so that
commit is f95c2d2 on `main`, with the same files. Ask's graded run records f14a117 with uncommitted changes: that is
ef0de3b on the `handoff` branch with the Claude API support that 234ff12 commits there. The page's own numbers:

| On the poster | Source |
|---|---|
| 14 of 14 chapters, 12 of 12 placed, 0 errors in who took part | `build/data/chapters.json`; `api/eval/persona_eval.py`, model off |
| identity precision and recall (both corpora) | `build/data/identity.json`, `build/data/identity_igneous.json` |
| one mailbox at a time = all at once; a mailbox deleted = never added | the six-mailbox check (PR #223), Nov 23 |
| killed mid-run, resumed = uninterrupted | the 120,139-email build, Dec 2 (issue #59) |
| two builds from scratch = identical; 33 checks, 0 violations | the student and the 120,139-email graph, Dec 3 |
| 26 links settled by their records | `build/data/lifecycle.json` |
| 52 tests | `api/tests/test_model_policy.py` and `test_mcp_policy.py` |
| 64 of 70 vs 56; 15 → 20, 14 → 19, 0 → 5 | `build/verify/isolate-*.json` and `.log` (Dec 3, 13:27 and 13:31 UTC, 4 CPUs) |
| 134 merged pull requests, 1,001 tests | GitHub and `pytest -q` at 597dd3f |
| §4's checker counts, §1's model name | the team's model-on run of the student (Dec 3, Bedrock) |
| §6's graded answers | `build/verify/ask-graded-2026-12-03.json` and its `-answers.jsonl` (Dec 3, current pipeline, the Claude API) |

## Rebuild

You need Python 3.12 or newer:

```bash
cd poster/build
uv venv .venv --python '>=3.12'
uv pip install --python .venv typst==0.15.2 fonttools segno
.venv/bin/python build.py --png 30      # out/poster.pdf (60 × 40 in) and out/poster.png (a preview at 30 dpi)
.venv/bin/python wordcount.py           # every word the poster prints, page and figures
```

The preview needs `pdftoppm` (poppler); without it `build.py` writes only the PDF. The build uses the figures as they
are (`figures/*.svg`). Each figure's script (`figures/<name>.py`) re-queries its numbers, read-only, and redraws it
from the databases its data file names: `igneous_persona_poster`, `igneous_eval_poster` and `igneous_scale`, built
with the model off at 597dd3f.
