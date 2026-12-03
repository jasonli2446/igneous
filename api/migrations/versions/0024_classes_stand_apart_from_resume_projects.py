"""A class folded into a project your resume lists stands on its own again.

Read with the model, your resume's projects are threads of their own (pinned registry rows, graph/profile.py), and
the resume is a record of each. Thread resolution (graph/resolve_threads.py) read a thread's course off every record
naming one, the resume's several codes included, and kept a pinned thread before a class when two were one, so a
class could be folded into a resume project that merely shared a record with it: the student's CS 341 and CS 452
went into "Raft-based sharded key-value store". A record naming several courses counts toward none now, a cluster
keeps its class first, and a project your resume says you did for a class is that class's part.

So each registry row resolution folded into a resume project's row (merged_by NULL: a part is folded the other way)
that a course code defines (one of its terms is a code, as graph/threads.py `course_code` reads one) is active again,
and the next rebuild resolves it as the code does now. Downgrading leaves the rows as they are: the code before this
revision folds them again on its next rebuild if its rules still say so.

Revision ID: 0024
Revises: 0023
"""
from alembic import op

revision = "0024"
down_revision = "0023"

# A course code as a whole term: a department of 2-5 letters and a 3-digit number (graph/threads.py COURSE), never a
# month or a word that numbers a place or a thing (threads.NOT_DEPARTMENTS).
COURSE = r"^([A-Za-z]{2,5}) ?[0-9]{3}$"
NOT_DEPARTMENTS = ("jan", "feb", "mar", "apr", "may", "jun", "june", "jul", "july", "aug", "sep", "sept", "oct", "nov",
                   "dec", "room", "rm", "suite", "ste", "unit", "apt", "floor", "gate", "route", "hwy", "exit", "page",
                   "pg", "box", "ext", "no", "nr", "ref", "pin", "lot", "seat", "row", "line", "issue", "error", "err",
                   "http", "rfc", "model", "step", "phase", "part", "item", "order", "vol", "fig")


def upgrade():
    words = ", ".join(f"'{w}'" for w in NOT_DEPARTMENTS)
    op.execute(f"""
        UPDATE thread_registry c SET status = 'active', merged_into = NULL, merged_by = NULL, updated_at = now()
        FROM thread_registry p
        WHERE c.status = 'merged' AND c.merged_into = p.key AND p.origin = 'profile' AND c.merged_by IS NULL
          AND c.origin IN ('name', 'burst')
          AND EXISTS (SELECT 1 FROM unnest(c.terms) t
                      WHERE t ~ '{COURSE}' AND lower(substring(t from '{COURSE}')) NOT IN ({words}))""")


def downgrade():
    pass
