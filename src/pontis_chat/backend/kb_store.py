"""Keep a private copy of the knowledge base in Postgres.

The documents are not in Git, so a hosted container starts without them. ``push`` copies the
local documents into the database from a laptop. ``pull`` writes them back to disk when the
container starts, before the app indexes them.

    python -m pontis_chat.backend.kb_store push [directory]
    python -m pontis_chat.backend.kb_store pull [directory]

The directory defaults to KNOWLEDGE_BASE_DIR. Both commands read DATABASE_URL.
"""

import sys
from pathlib import Path

from sqlalchemy import Engine, text

from pontis_chat.rag.documents import document_paths


def push(engine: Engine, kb_dir: str | Path) -> int:
    """Replace the stored copy with the documents under ``kb_dir``. Returns how many were stored."""
    root = Path(kb_dir)
    rows = [
        {
            "path": path.relative_to(root).as_posix(),
            # Read as the loader does, and drop NUL characters, which Postgres text cannot hold.
            "content": path.read_text(errors="ignore").replace("\x00", ""),
        }
        for path in document_paths(root)
    ]
    if not rows:
        # An empty or mistyped directory must not wipe the copy the hosted app depends on.
        raise ValueError(f"No knowledge-base documents found under {root}")
    with engine.begin() as connection:
        connection.execute(text("DELETE FROM kb_files"))
        connection.execute(
            text("INSERT INTO kb_files (path, content) VALUES (:path, :content)"), rows
        )
    return len(rows)


def pull(engine: Engine, kb_dir: str | Path) -> int:
    """Write the stored documents under ``kb_dir``. Returns how many were written."""
    root = Path(kb_dir).resolve()
    with engine.connect() as connection:
        rows = connection.execute(
            text("SELECT path, content FROM kb_files ORDER BY path")
        ).all()
    for row in rows:
        target = (root / row.path).resolve()
        # The paths come from the database, so keep every file inside the target directory.
        if not target.is_relative_to(root):
            raise ValueError(
                f"Stored path leaves the knowledge-base directory: {row.path}"
            )
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(row.content, encoding="utf-8")
    return len(rows)


def main(arguments: list[str]) -> None:
    # Imported here so the functions above can be used without a full environment.
    from pontis_chat.agent.service import ChatSettings
    from pontis_chat.appconfig import AppConfig
    from pontis_chat.backend.database import database_engine

    if not arguments or arguments[0] not in ("push", "pull"):
        sys.exit(__doc__)
    directory = (
        arguments[1] if len(arguments) > 1 else ChatSettings().knowledge_base_dir
    )
    engine = database_engine(str(AppConfig().database_url))
    try:
        if arguments[0] == "push":
            print(f"Stored {push(engine, directory)} documents from {directory}")
        else:
            count = pull(engine, directory)
            print(
                f"Wrote {count} documents to {directory}"
                if count
                else "No stored documents; run push first"
            )
    finally:
        engine.dispose()


if __name__ == "__main__":
    main(sys.argv[1:])
