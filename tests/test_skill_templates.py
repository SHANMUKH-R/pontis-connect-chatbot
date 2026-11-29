"""The templates in the skill folder must match what the code reads."""

import json
from pathlib import Path

from pontis_chat.rag.documents import chunk_document

SKILLS = Path(__file__).resolve().parents[1] / "skills"


def test_document_template_loads_as_a_knowledge_base_document():
    chunks = chunk_document(
        SKILLS / "add-knowledge-base-document" / "document-template.md"
    )

    assert chunks, "the template must be a current document with a body"
    assert chunks[0].url.startswith("https://") and chunks[0].doc_type == "page"
    assert chunks[0].as_of == "YYYY-MM-DD"


def test_guardrail_test_template_has_the_fields_of_the_stress_set():
    template = json.loads(
        (SKILLS / "add-guardrail-test" / "test-case-template.jsonl").read_text()
    )
    stress_set = (
        Path(__file__).resolve().parents[1] / "eval" / "stress" / "stress_tests.jsonl"
    )
    existing = json.loads(stress_set.read_text().splitlines()[0])

    assert set(template) == set(existing)
