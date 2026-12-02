"""A name a mail header gives an address outranks what the address spells, unless it only shortens it.

A one-word display name or an initial and a surname ("Clifts", "J. Wise") used to rank with the name an address's local
part spells, so the longer won: coachcfb@ read "Coachcfb", ban_bury@ "Ban Bury". It now ranks as a header name, below
one that reads as a person's two words, unless it only shortens the full name the address spells ("J. White" for
jennifer.white@): graph/spine.py, `_header_name`. The rank is stored with each record's
support row (`spine_node_support`, migration 0012), so every mail record is pending for the spine once more, and the
next pipeline run builds it with the names its headers give.

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade():
    op.execute("UPDATE source_items SET spined_hash = NULL WHERE spined_hash IS NOT NULL AND source IN ('email', 'gmail')")


def downgrade():
    pass  # the names the records gave stay valid; code of either revision builds a changed record its own way
