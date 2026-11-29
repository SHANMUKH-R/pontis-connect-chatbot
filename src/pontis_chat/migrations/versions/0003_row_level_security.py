"""Close the tables to everything except the application's own database role.

Managed Postgres services such as Supabase publish every table in the public schema through an
automatic web API. A table without row level security is readable and writable through it.
Enabling row level security with no policies denies that access. The role that owns the tables,
which is the role the application and the migrations connect as, is not affected.

Every later migration that creates a table must enable row level security on it too;
the backend tests fail if one does not.
"""

from alembic import op

revision = "0003_row_level_security"
down_revision = "0002_kb_files"
branch_labels = None
depends_on = None

TABLES = (
    "sessions",
    "messages",
    "question_log",
    "token_usage",
    "uploads",
    "request_budget",
    "kb_files",
    "alembic_version",
)


def upgrade():
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
