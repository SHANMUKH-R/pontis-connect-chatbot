"""Record whether a question came from a first-time visitor.

The chat asks each browser once, "Is this your first time on this website?". The answer travels
with every question: true for a newcomer inside their first day, false for everyone else, and
empty when the visitor has not answered. No visitor identifier is stored.
"""

from alembic import op

revision = "0004_first_visit"
down_revision = "0003_row_level_security"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE question_log ADD COLUMN first_visit boolean")


def downgrade() -> None:
    op.execute("ALTER TABLE question_log DROP COLUMN first_visit")
