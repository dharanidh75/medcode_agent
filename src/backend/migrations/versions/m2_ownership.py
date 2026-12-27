"""Supabase ownership and atomic reviews. Existing unowned records remain private."""

from pathlib import Path
from alembic import op

revision = "m2_ownership"
down_revision = None


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    raise RuntimeError(
        "Removing ownership would expose records. Restore a verified pre-M2 backup instead."
    )
