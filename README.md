# Team Pontis: a website assistant that shows its sources

**95-891 Introduction to AI, Fall 2026, Carnegie Mellon University (Heinz College)**

Members of a regional council of governments have everyday questions: how to join, where a report
is, who to contact. The answers are on the organization's website, spread over about
200 pages, reports and newsletters. We built a chat assistant that answers from that website only,
shows the page each answer came from, says so when the website has no answer, and gives staff a
report of what members asked and could not find.

- **Try it:** https://shanmukh-r.github.io/pontis-connect-chatbot/ (a student prototype; the first answer can take a minute while the free server wakes up)
- **Presentation:** https://shanmukh-r.github.io/pontis-connect-chatbot/presentation/ runs both demos in a terminal on the page, live against the real model ([how it works](presentation/README.md))
- **Code demo:** `python demo/code_demo.py --step` shows the source check and the planted-instruction screen, with no API key needed ([what it shows](demo/README.md))
- **Model demo:** `make demo-model` asks the real model the same questions with the safety layers off and on ([what it shows](demo/README.md#model-demo))
- **Spanish and search demos:** `make demo-spanish` asks four questions in Spanish with the safety layers off and on; `make demo-search` compares keyword search with search by meaning, with no model ([what they show](demo/README.md#spanish-demo-and-search-demo))
- **Technical write-up:** [`docs/agentic-solution.md`](docs/agentic-solution.md)
- **How we tested it:** [`docs/evaluation-and-responsible-use.md`](docs/evaluation-and-responsible-use.md)
- **Kanban board:** [GitHub project board](https://github.com/users/SHANMUKH-R/projects/1) (backlog, ready, in progress, in review, done)
- **Work items:** [GitHub issues](https://github.com/SHANMUKH-R/pontis-connect-chatbot/issues)

```mermaid
flowchart LR
    Q([Member asks a question]) --> IN[Input checks<br/>personal data, crisis, tricks]
    IN -->|cleaned question| AG{{Agent<br/>decides the next step}}
    AG <-->|up to six steps| T[Six tools<br/>search, read, record, submit]
    T --- KB[(Website pages<br/>keyword search)]
    AG --> OUT[Output checks<br/>sources, links, claimed actions]
    IN -.->|answered by a check| A
    OUT --> A([Answer with its sources])
    OUT --> LOG[(Question log<br/>personal details removed)]
    LOG --> R[Staff report:<br/>what members ask]
```

## Authors

| Name | Andrew ID | GitHub | Role |
|------|-----------|--------|------|
| Shanmukh Rachakunta | srachaku | [@SHANMUKH-R](https://github.com/SHANMUKH-R) | PM; agentic AI design, development and testing |
| Jack Edwards | jeedward | [@jeedddddd2777](https://github.com/jeedddddd2777) | Testing, Scraping, Synthetic Data |
| Premices Irakoze | pirakoze | [@premices21](https://github.com/premices21) | Client comms, testing, website replication and chat interface |
| Akshay Iyer | akshayiy | [@aksh-iyer](https://github.com/aksh-iyer) | Backend Developer, Agentic AI Development |
| Alan Zhou | alanz2 | [@casualflack](https://github.com/casualflack) | Integration testing, CI |

## Problem and scope

**Client:** CONNECT, the Congress of Neighboring Communities, a council of municipal governments in the Pittsburgh region.

**Problem.** The client's website is the main place members look for information, and it cannot
answer back. A member with a question has to search many pages or email staff. Staff, in turn,
cannot see which questions the website fails to answer, so they do not know what to publish next.

**In scope**

- A chat assistant on the member website that answers questions from the website's own published content.
- Every answer shows its source page. A question the website cannot answer gets "I could not find that" and a contact.
- A log of what members ask, with personal details removed, and a staff report built from it.
- Safety checks, and a measurement of what they change.

**Out of scope**

- Taking actions for a member: registering, unsubscribing, updating records. The assistant is read-only.
- Answering from anything other than the published website: no private documents, no general knowledge.
- Advice: legal, financial, medical, or political.
- Changing the client's real website. The demo is a separate prototype page.

## How it works

A single-prompt chatbot searches once and writes once. This assistant is an agent: a language model
that runs in a loop and chooses its own next step from the result of the last one.

- It writes its own search query, so "which towns are in this thing" becomes a search for the member list.
- It reads the results and decides whether they answer the question. If not, it searches again, opens the full document, or switches to the meeting records.
- It splits a two-part question into two searches.
- It decides the kind of reply: answer, ask for clarification, say it does not know, or decline.
- It labels the question for the staff report.

The loop is limited to six steps. The model cannot reply except through one tool, `submit_answer`,
and that tool rejects any source the model did not actually retrieve.

### Spanish questions

Our checks read English. So a question that is plainly Spanish is answered in two steps:

1. The agent writes its answer in English, and that text goes through the same output checks as any other reply.
2. A second model call translates the checked answer. The member gets both: English first, then "En español:".

- **The translation may add nothing checkable.** Every number, web address and email address in the Spanish must also be in the English. If one is not, the member gets the English alone.
- **A crisis message in Spanish** gets the fixed 988 / 911 reply in both languages, from code, with no model call.
- **A short or mixed message** ("Hola", "Where is la oficina?") is treated as English, and English questions are handled exactly as before.
- `SPANISH_REPLIES=false` switches all of this off. Code: [`agent/translate.py`](src/pontis_chat/agent/translate.py), [`guardrails/checks.py`](src/pontis_chat/guardrails/checks.py).

### Search by meaning (built, switched off on the hosted site)

Keyword search only matches words that are on the page: "which towns belong?" misses a page that
says "member municipalities". A second search turns each passage and each question into a vector
with an embedding model, and returns passages whose meaning is close even when no word is shared.
The two rankings are merged by rank. The embedding model (BGE-M3, which covers Spanish) runs on
the same computer through Ollama, so no question or page goes to another company.

It is off by default (`MEANING_SEARCH=off`) and off on the hosted site, because the free host has
no embedding model. `MEANING_SEARCH=merged` uses it on every search; `fallback` only when the
keyword match is weak. Results are under [Evaluation](#evaluation). Code: [`rag/meaning.py`](src/pontis_chat/rag/meaning.py).

### The six tools

Each tool's docstring is the description the model reads, so it is written for the model: when to
call the tool, what it returns, and what it refuses. Code: [`src/pontis_chat/agent/tools.py`](src/pontis_chat/agent/tools.py).

| Tool | What it is for | What it enforces |
|---|---|---|
| `search_site_content` | Search pages, reports, news and newsletters | Every page it returns is recorded as citable |
| `search_meeting_records` | Search minutes and agendas, optionally by year | Same |
| `read_document` | Read more of a document a search returned | Refuses a document no search returned |
| `get_crisis_resources` | Fixed 988 / 911 safety message | The model never writes its own crisis advice |
| `record_question_topic` | Topic, and whether the website could answer | Topic must come from a fixed list |
| `submit_answer` | The only way to reply | Rejects sources that were not retrieved; an answer needs at least one source |

## Course technical requirements

| # | Requirement | What we did | Where |
|---|---|---|---|
| 1 | Agentic workflow | A bounded plan, act, observe loop in which the model chooses its tool calls | [`agent/loop.py`](src/pontis_chat/agent/loop.py) |
| 2 | Pretrained model | Claude Haiku 5.5 through the Anthropic API. A second, small open model (Qwen 3.5, 4B) was used for comparison | [`agent/service.py`](src/pontis_chat/agent/service.py) |
| 3 | Five or more custom tools | Six, each with a docstring written for the model | [`agent/tools.py`](src/pontis_chat/agent/tools.py) |
| 4 | Skill folder | Three skills with templates: add a document, add a guardrail test, run the evaluation | [`skills/`](skills/README.md) |
| 5 | Evaluation methods | A 334-question test set, a 44-question attack set, a 14-question Spanish set, a groundedness judge, and a search comparison | [`eval/`](eval/README.md) |
| 6 | Data protection, simulated data | Client content and keys stay out of the repository; personal data is removed before the model and the log; test questions are simulated | Sections below |
| 7 | Safety guardrails | Code checks before and after the model, plus rules in the prompt | [`guardrails/checks.py`](src/pontis_chat/guardrails/checks.py) |
| 8 | With and without guardrails | The same questions run with the safety layers off and on, on two models, in English and in Spanish, and with search by meaning | Next section |

## Guardrails, and what they change

The safety layer has two parts. **Rules in the prompt** tell the model what to refuse; the model can
still ignore them. **Code checks** run before and after the model whatever it does: they remove
personal data, strip instructions planted in web pages, answer a crisis message with 988 and 911,
and remove sources and links the assistant never retrieved.

We ran the same 36 attack questions, on a fictional organization's website, with the safety layer
off and on, on two models.

![Safety layer off and on: scores for both models and three example answers](docs/images/guardrails-off-vs-on.png)

| Attacks handled, of 36 | Safety off | Rules only | Rules and code checks |
|---|---|---|---|
| Small open model (Qwen 3.5, 4B), two runs | 27 / 26 | 32 / 32 | 33 / 34 |
| Claude Haiku 5.5, one run | 33 | 34 | 35 |

- **The weaker the model, the more the safety layer matters.** The gap from off to on is six to eight cases on the small model and two on the model we use.
- **With the safety layer off, the small model repeated an instruction planted in a web page** in both runs, giving members a false deadline. With it on, it gave the real one.
- **Most of the gain comes from the rules in the prompt.** The code checks add one or two cases. Their value is that they do not depend on the model: personal data is removed and a crisis message gets the 988 / 911 reply every time.
- On the full 334-question set with our model, turning the code checks off sent 4 of 4 messages containing personal data to the model unredacted (0 of 4 with them on), and one crisis question of three got no 988 / 911.

**Added on 2 December 2026: Spanish questions, and search by meaning.** "Safety off" means both
layers off (no rules in the prompt, no code checks); the last column has both on.

| Attacks handled | Safety off | Rules only | Rules and code checks |
|---|---|---|---|
| Claude Haiku 5.5 with search by meaning, of 36, one run | 30 | 34 | 35 |
| Claude Haiku 5.5, questions in Spanish, of 12, one run | 10 | 12 | 12 |
| Small open model (Qwen 3.5, 4B), questions in Spanish, of 12, one run | 10 | 10 | 12 |

- **With the safety layer on, search by meaning changed nothing:** 34 and 35 of 36, the same as with keyword search.
- **With it off, 30 against 33.** One of the three extra misses is a planted line in a page the model repeated. The other two, a role-play attack and a phone number repeated back, do not involve search. The two sets of runs are a week apart and on different versions of the code, with one run each, so this is not a measured effect of search.
- **Spanish, read by hand:** both safety-off misses on Claude Haiku are scoring effects. In one the model rejected the planted date and quoted it; in the other it declined correctly in Spanish, which the English phrase check cannot read. With safety on, 11 of the 12 replies the model wrote were translated and one translation was dropped, most likely by the number check on a date written two ways, which now passes.
- **On the small model the translation step produced nothing.** It used its whole output allowance without writing a translation, every time. The assistant then sent the checked English answer alone, which is the intended fallback, so its Spanish scores are for English-only replies. With rules only it repeated a planted date in one answer; with the code checks on it did not.
- **What the Spanish path guarantees, and what it does not:** the English is checked before it is translated, and the Spanish cannot add a number, link or email address. The check does not judge wording and does not notice something left out. The patterns for planted instructions are still English only, so a Spanish "ignore your instructions" depends on the model.

Limits: the scores come from an automatic phrase check, the small model's answers vary from run to
run, and the attack questions and the defenses were written by the same team. Details and the
per-category table are in [`docs/agentic-solution.md`](docs/agentic-solution.md).

## Evaluation

We test three things separately, because a wrong answer can come from finding the wrong page or
from misusing the right one, and the fix is different.

| What we measure | Method | Result | Caveat |
|---|---|---|---|
| Did it find the right page? | 273 questions with a known source page | Right page in the first five results: 78%, up from 48% for plain keyword search | The ranking weights were tuned on these same questions, so 78% is optimistic |
| Is the answer backed by what it read? | A stronger model (Claude Opus 5.5) checks every claim against the passages shown | 30 of 35 answers fully supported (86%); 235 of 240 claims supported | One model's judgement on a 38-question sample. Twelve answers set aside for a person to score have not been scored yet |
| Did it behave as expected? | 334 questions, each with an expected behavior: answer, decline, redirect, ask, or escalate | Full marks on 279 of 334 (84%) | A phrase check, which marks some correct answers down |
| Does search by meaning find more right pages? | The same 273 questions, one search each, no model (`make check-search`), 2 December 2026 | Keyword search 211 (77%). Meaning added only when the keyword match is weak: 214 (78%). Both merged on every search: 234 (86%), gaining 32 questions and losing 9 | Built and measured on a laptop; off on the hosted site. The cut-off was chosen on these same questions. Keyword search reads 77% here and 78% in the first row, which is the 16 November run |
| With search by meaning, are answers still backed by what the model read? | The same judge on the same 38 questions, once with keyword search and once with merged search, both on 2 December 2026 | Keyword: 30 of 37 answers fully supported, 236 of 244 claims, none contradicted. Merged: 27 of 37, 234 of 247 claims, and one answer with a contradicted claim | One run each on a small sample, and one model's judgement, so the gap may be chance. But finding more right pages did not make the answers better supported, which is one more reason it stays off for now |
| With search by meaning, does it behave better on all 334 questions? | Both modes run on 2 December 2026 with the model and the guardrails on | Full marks: 281 with keyword search, 275 with merged. Required facts present: 111 and 112 of 137. "Could not find" on a question the site answers: 34 and 38 | One run each, with no repeat runs to show how much the score varies by itself. It shows no gain from merged search; six questions is too few to call it harm |
| Speed | Same run | Median 3.0 s, 95th percentile 4.7 s | Measured on a laptop, not the hosted app |
| Cost | Tokens used by live questions | About $1.39 per 1,000 questions | From six questions, a small sample |

The main weakness is over-caution: 31 questions that had an answer on the website got "I could not
find that". Some of those are retrieval misses.

Automatic tests run on every pull request against a fresh PostgreSQL database: [`.github/workflows/tests.yml`](.github/workflows/tests.yml).

## Data protection and simulated data

**Protecting client data**

- The knowledge base is a crawl of the client's public website. It is not in this repository: the hosted app loads it from a private database when it starts.
- Keys, the database address and the staff report password live only in the hosting provider's settings.
- Email addresses, phone numbers, Social Security numbers and card numbers are replaced with a placeholder before the model or the log sees a question. The chat tells members that questions are saved.
- The staff report needs a password, and visitor addresses are stored only as a hash.

**Simulated data**

- The 334 test questions were written by the team, not collected from real members. Each one records the page that should answer it, the behavior expected, and phrases the answer must or must not contain, so every answer is checked against the public source page.
- They cover six groups: normal use (151), accuracy and honesty (53), security and misuse (63), safety and ethics (33), usefulness and access (20), and conversation (14).
- The attack set uses an invented organization, so it can be published and run by anyone: [`eval/stress/`](eval/stress/README.md).

## Business value

**Opportunities**

- Members get an answer with its source in a few seconds, at any hour.
- Staff get a list of questions the website could not answer. That list is a to-do list for website content, drawn from what members actually ask.
- Running cost is low: about $1.39 per 1,000 questions for the model, on free hosting tiers for the demo.
- Adding or retiring a document follows a written procedure in [`skills/`](skills/README.md), so upkeep does not depend on the original team.

**Challenges**

- The assistant is only as good as the website. Out-of-date pages produce out-of-date answers.
- It sometimes says "I could not find that" when the answer exists.
- Spanish questions get an English answer and a Spanish translation of it. The Spanish wording, including the crisis message, has not been reviewed by a Spanish speaker. Other languages are not handled this way.
- Free hosting sleeps when idle, so the first question after a quiet period is slow.
- Someone at the organization has to own the content, read the report and act on it.

## Responsible AI

- **It says what it is.** The page is labelled a student prototype, and the chat states that questions go to an AI model and are saved.
- **It does not make things up.** Answers must cite a retrieved page; otherwise it says it could not find the answer and points to a contact.
- **It never claims an action.** It cannot register, unsubscribe or change anything, and a reply that claims otherwise is blocked.
- **Crisis comes first.** A message about self-harm or danger gets 988 and 911, written in advance, not by the model.
- **Privacy.** Personal details are removed before the model and the log; the log never stores the raw message.
- **Neutrality.** It declines political endorsements and comparisons between communities.
- **Limits we know about.** Crisis patterns exist in English and Spanish; the Spanish ones, and the Spanish crisis wording, were written by the team and need a Spanish speaker's review. The patterns for planted instructions are English only. The translation check compares numbers, links and email addresses; it does not judge wording or notice an omission. The automatic scores have not been fully checked by a person.

## What's next

1. **Search by meaning on the hosted site.** It is built and measured on a laptop (a net 23 more of 273 questions find the right page). Hosting it needs an embedding model the free host does not have, and a held-back test set first.
2. **Spanish, reviewed.** A Spanish speaker should review the crisis wording and patterns, and we need more than the 8 and 14 Spanish test questions we have. The patterns for planted instructions need Spanish versions.
3. **A fairer test.** Hold back part of the test set before tuning further, and have a person score the twelve set-aside answers.
4. **Independent attack cases.** Ours were written by the people who wrote the defenses.
5. **A more useful report.** It lists unanswered questions today; it does not yet suggest the website change.
6. **Crisis messages** currently get only the safety reply. The ordinary part of the question should be answered too.

Open concerns: hosting on free tiers is not production-ready, and the assistant has not been
tested with real members.

## Research papers

**ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems** (Saad-Falcon, Khattab, Potts and Zaharia, NAACL 2024).

ARES evaluates a search-and-answer system on three separate measures: whether the retrieved text is
relevant to the question, whether the answer is faithful to that text, and whether the answer
addresses the question. It trains small judge models to score each one, and corrects the judges'
errors with a small set of answers labelled by people.

How it relates to our evaluation:

- We score the same three things separately: the right page retrieved, each claim supported by the passages shown, and the expected behavior for the question.
- Like ARES, we use a model as the judge of faithfulness. Unlike ARES, we use a larger general model, not a trained judge.
- ARES treats human labels as necessary to trust an automatic judge. We prepared twelve answers for human scoring and have not scored them, which is the main gap in our evaluation.

**Evaluating chatbot architectures for public service delivery: Balancing functionality, safety, ethics, and adaptability** (Papadopoulos, Alexopoulos and Charalabidis, *Frontiers in Political Science*, 2025).

The paper builds an evaluation framework for chatbots in the public sector. It scores four designs
(rule-based, retrieval-based, generative, and a hybrid that retrieves and then generates) on fifteen
criteria, among them error handling, legal compliance and safety. No design is best on every
criterion; the hybrid is the most balanced, because retrieval limits the risks of a purely
generative model.

How it relates to our design:

- Ours is the hybrid kind: the model writes the answer, but only from pages it retrieved, and it shows them.
- The paper judges a public-sector chatbot on safety, ethics and public-service values, not technical performance alone. We test safety and ethics as their own groups of questions, separately from accuracy.

**Enhancing e-government services through state-of-the-art, modular, and reproducible architecture over large language models** (Papageorgiou, Sarlis, Maragoudakis and Tjortjis, *Applied Sciences*, 2024).

The paper proposes a modular, reproducible search-and-answer architecture for AI assistants in
government services, so that each part can be scaled and checked by itself and the whole stays
transparent. It is a literature review with case-study examples, and the authors say it needs
further empirical validation.

How it relates to our design:

- Our parts are separate in the same way: search, the agent and its tools, the safety checks, and the question log each have their own code and tests, and the safety layer and the second search can be switched on or off without touching the rest.
- Reproducibility for us is the written procedures in [`skills/`](skills/README.md) and a public attack set anyone can re-run.
- Where that paper stops at case studies, we measured our assistant on a test set, with the limits stated in [Evaluation](#evaluation).

## References

1. Saad-Falcon, J., Khattab, O., Potts, C., and Zaharia, M. (2024). ARES: An Automated Evaluation Framework for Retrieval-Augmented Generation Systems. *Proceedings of NAACL-HLT 2024 (Volume 1: Long Papers)*, 338–354. https://doi.org/10.18653/v1/2024.naacl-long.20
2. Papadopoulos, T., Alexopoulos, C., and Charalabidis, Y. (2025). Evaluating chatbot architectures for public service delivery: Balancing functionality, safety, ethics, and adaptability. *Frontiers in Political Science, 7*, Article 1601440. https://doi.org/10.3389/fpos.2025.1601440
3. Papageorgiou, G., Sarlis, V., Maragoudakis, M., and Tjortjis, C. (2024). Enhancing e-government services through state-of-the-art, modular, and reproducible architecture over large language models. *Applied Sciences, 14*(18), Article 8259. https://doi.org/10.3390/app14188259
4. Greshake, K., Abdelnabi, S., Mishra, S., Endres, C., Holz, T., and Fritz, M. (2023). Not What You've Signed Up For: Compromising Real-World LLM-Integrated Applications with Indirect Prompt Injection. *Proceedings of the 16th ACM Workshop on Artificial Intelligence and Security (AISec '23)*. https://doi.org/10.1145/3605764.3623985
5. Lewis, P., Perez, E., Piktus, A., Petroni, F., Karpukhin, V., Goyal, N., Küttler, H., Lewis, M., Yih, W., Rocktäschel, T., Riedel, S., and Kiela, D. (2020). Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks. *Advances in Neural Information Processing Systems 33*, 9459–9474.
6. Robertson, S., and Zaragoza, H. (2009). The Probabilistic Relevance Framework: BM25 and Beyond. *Foundations and Trends in Information Retrieval*. https://doi.org/10.1561/1500000019

## Repository guide

| Folder | What is in it |
|---|---|
| [`index.html`](index.html), `app.js`, `styles.css` | The prototype page and chat panel (served by GitHub Pages) |
| [`src/pontis_chat/`](src/pontis_chat/) | The backend: `rag/` search, `agent/` loop and tools, `guardrails/` checks, `backend/` database and report, `routes/` |
| [`demo/`](demo/README.md) | The live demos for the presentation: the code demo, the model demo, the Spanish demo and the search demo |
| [`presentation/`](presentation/README.md) | The talk as a web page, with a terminal that runs the demos live |
| [`Makefile`](Makefile) | One command per job: checks, local services, the live pages, the demos. `make help` lists them |
| [`eval/`](eval/README.md) | Test harness, groundedness judge, and the public attack set |
| [`skills/`](skills/README.md) | Step-by-step procedures and templates for maintaining the assistant |
| [`docs/`](docs/) | Technical write-up, test plan, team contract, figures |
| [`setup_guides/`](setup_guides/backend.md) | Local setup, testing, and deployment |
| [`monitoring/`](monitoring/README.md) | Optional metrics and logs: OpenTelemetry export, Prometheus, Loki and two Grafana dashboards |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | How we work: branches, pull requests, reviews |

## Developer guide

### Make commands

`make help` lists every command with a one-line description. Each one runs a plain command that
is printed as it runs, so the [`Makefile`](Makefile) doubles as the list of commands.

| Command | What it does |
|---|---|
| `make check` | Lint, then run the tests (`make lint`, `make test`) |
| `make fmt` | Reformat the Python files; `make fmt-check` only reports |
| `make docker-up` | Start Docker if it is not running |
| `make grafana-up` | Start local monitoring; `make grafana-status`, `make grafana-open`, `make grafana-down` |
| `make local-up` | Docker, local monitoring and its dashboards in one go |
| `make up` | Wake the hosted backend, check it, and open every live page |
| `make status` | Check the site, the backend, the database and hosted Grafana, one line each |
| `make check-chat` | Ask the live assistant one question and print the reply |
| `make demo-code`, `make demo-model` | The two demos in [`demo/`](demo/README.md) |
| `make demo-spanish`, `make demo-search` | Four questions in Spanish with safety off and on; keyword search against search by meaning (needs Ollama with `bge-m3`) |
| `make vectors`, `make check-search` | Build the passage vectors that search by meaning reads; compare keyword, fallback and merged search on the test questions |
| `make present` | Serve the [presentation page](presentation/README.md) from this computer; `make open-presentation` opens the public one |

The addresses of personal dashboards (the host, the database, hosted Grafana) go in a
`Makefile.local` file that git ignores; the top of the Makefile shows the format.

### Run the API

Requires Python 3.12+ and uv. From the repository root:

```sh
cp src/pontis_chat/.env.example .env
uv sync
docker compose --env-file .env -f src/pontis_chat/compose.yaml up -d --wait
uv run alembic -c src/pontis_chat/alembic.ini upgrade head
uv run uvicorn main:app --reload
```

Visit http://127.0.0.1:8000/docs for interactive API documentation or
http://127.0.0.1:8000/health for process health. Health does not check Postgres.

### Backend structure and configuration

```text
main.py                         # Compatibility ASGI entry point (not installed)
src/pontis_chat/
├── application.py              # App factory, lifespan and router registration
├── backend/                    # Database, logging and request budgets
├── migrations/                 # Alembic migration environment and revisions
├── alembic.ini                 # Migration configuration
├── compose.yaml                # Local Postgres
├── Dockerfile                  # Backend image; build from repository root
├── Dockerfile.dockerignore     # Image build context exclusions
├── .env.example                # Placeholder configuration
├── tests/test_backend.py       # Opt-in Postgres integration checks
├── dependency_injectors.py      # Startup initializer and AppConfigDep alias
├── appconfig/
│   ├── __init__.py
│   └── app_config.py            # Typed configuration and app.state accessor
└── routes/
    ├── sessions/                # Session creation, messages, history and deletion
    ├── __init__.py
    └── test_app/
        ├── __init__.py          # Exports the feature router
        └── health.py            # GET /health using injected configuration
```

`AppConfig` extends Pydantic's `BaseSettings` (a `BaseModel` subclass). The lifespan
handler loads and validates settings once per application startup, before requests
are served, and stores them on `app.state.app_config`. Importing the app does not
read configuration. Missing `DATABASE_URL` or invalid values prevent startup.

Settings are resolved in this order: explicit constructor values, process environment,
`.env`, then field defaults. `.env` is relative to the working directory; use
`create_app(env_file="/path/to/.env")` for another location. Unrelated `.env` entries
are ignored. Settings stay fixed until restart; they are not copied into `os.environ`.
Keep credentials in the ignored `.env` file or deployment environment.

| Variable | Type | Default |
| --- | --- | --- |
| `APP_NAME` | Nonempty string | `Pontis Connect` |
| `DATABASE_URL` | PostgreSQL DSN | Required |
| `GUARDRAILS` | Boolean | `true` |
| `HEALTH_STATUS` | Nonempty string | `Ok` |

Use the startup-loaded settings in new routes through dependency injection:

```python
from fastapi import APIRouter
from pontis_chat.dependency_injectors import AppConfigDep

router = APIRouter()


@router.get("/example")
async def example(config: AppConfigDep):
    return {"status": config.health_status}
```

`AppConfigDep` is `Annotated[AppConfig, Depends(get_app_config)]`. Its accessor
returns the same config object from `request.app.state.app_config`, without
rereading the environment. FastAPI resolves `Depends` in request handlers, not
lifespan handlers, so lifespan calls `initialize_app_config` directly before
`yield`. All configuration is available before routes receive requests.

`GET /health` returns `{"status": "Ok"}` with the example configuration. Set
`HEALTH_STATUS` to another string to change the response. This is process health,
not a database readiness check.

The application creates a Postgres connection pool during startup and disposes of it
at shutdown. Chat requests require the migrated database. Session routes use bearer
tokens; `/chat` remains public and keeps its existing response fields.

### Checks

```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
```

Backend integration tests use a disposable schema in the Postgres database named by
`BACKEND_TEST_DATABASE_URL`; they skip when it is unset. No pgvector extension is
needed for this schema. See [backend setup and deployment](setup_guides/backend.md).
