"""Private copy of the knowledge-base documents, for hosts that start without them on disk."""

from alembic import op

revision = "0002_kb_files"
down_revision = "0001_backend"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE TABLE kb_files (
            path text PRIMARY KEY,
            content text NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT now()
        )
    """)


def downgrade():
    op.execute("DROP TABLE kb_files")
