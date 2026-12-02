"""Your corrections keep the verdict they replaced.

When you say a link is right or wrong, your verdict takes the link's row in `edge_verdicts`. The row now also keeps
what was there before: the verifier's verdict, or the one a link's own record settled (`prior_verdict`,
`prior_confidence`, `prior_source`), empty where nothing had judged the link. With it, the verifier's precision can be
measured against your corrections (api/eval/labels_eval.py). A row already corrected keeps no prior.

Revision ID: 0022
Revises: 0021
"""
from alembic import op

revision = "0022"
down_revision = "0021"


def upgrade():
    op.execute("""ALTER TABLE edge_verdicts ADD COLUMN prior_verdict text, ADD COLUMN prior_confidence real,
                                            ADD COLUMN prior_source text""")


def downgrade():
    op.execute("ALTER TABLE edge_verdicts DROP COLUMN prior_verdict, DROP COLUMN prior_confidence, DROP COLUMN prior_source")
