"""Embed a knowledge base's site passages and save the vectors that search by meaning reads.

    python -m pontis_chat.rag.build_vectors --kb data/knowledge_base --out data/vectors

Run it again whenever a document is added, changed or retired: vectors made from other text are
ignored, and search falls back to keywords until they are rebuilt.
"""

import argparse

from pontis_chat.rag.documents import load_chunks
from pontis_chat.rag.meaning import (
    EmbeddingUnavailable,
    MeaningIndex,
    openai_compatible_embedder,
)


def main() -> None:
    parser = argparse.ArgumentParser(description="Embed a knowledge base's site passages and save the vectors.")
    parser.add_argument("--kb", default="data/knowledge_base")
    parser.add_argument("--out", default="data/vectors")
    parser.add_argument("--model", default="bge-m3")
    parser.add_argument("--base-url", default="http://localhost:11434/v1")
    arguments = parser.parse_args()
    # The same passages, in the same order, as the keyword index for site content.
    chunks = [c for c in load_chunks(arguments.kb) if c.url and not c.is_meeting_record]
    embed = openai_compatible_embedder(arguments.base_url, arguments.model, timeout=120.0)
    try:
        index = MeaningIndex.build(chunks, embed)
    except EmbeddingUnavailable as error:
        raise SystemExit(
            f"Could not reach the embedding model at {arguments.base_url} ({error}). "
            f"Is Ollama running, and has `ollama pull {arguments.model}` been run?"
        ) from error
    index.save(arguments.out, model=arguments.model)
    print(f"saved {len(chunks)} passage vectors to {arguments.out}")


if __name__ == "__main__":
    main()
