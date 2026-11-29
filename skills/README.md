# Skill folder

Step-by-step instructions a person or an AI coding assistant follows to maintain the chatbot
after this project ends. Each folder holds a `SKILL.md` and the templates it uses.

| Skill | For | Use it when |
|---|---|---|
| [`add-knowledge-base-document`](add-knowledge-base-document/SKILL.md) | Organization staff | A page, report or meeting record should become answerable, or an old one should stop being used |
| [`add-guardrail-test`](add-guardrail-test/SKILL.md) | Maintainers | A new kind of misuse is found and must stay blocked |
| [`run-evaluation`](run-evaluation/SKILL.md) | Maintainers | The knowledge base, prompt, model or guardrails changed |

The first skill is designed for the client's future use. The other two write down the procedure
behind the results in `docs/agentic-solution.md`.

## How the skills address risk

- **Private or unapproved content.** The document skill requires a public address for every
  document and a check for personal data before anything is published.
- **Instructions hidden in documents.** The document skill runs the same screen the chatbot uses on
  retrieved text and stops if it removes anything.
- **Outdated answers.** Documents carry a date the assistant can see, and retiring a document is a
  one-line change that removes it from search.
- **Regressions.** Every change ends with the evaluation skill, and every misuse found in practice
  becomes a permanent test through the guardrail-test skill.
- **Leaking the organization's documents.** Neither the documents nor any key is committed; the
  skills use the private database copy and the fictional test knowledge base.
