---
name: add-knowledge-base-document
description: Add, update or retire a document the website assistant answers from. Use when a page, report, newsletter or meeting record should become answerable, when the assistant answers "I couldn't find that" for something the organization has published, or when an outdated document should stop being used.
---

# Add, update or retire a knowledge-base document

The assistant answers only from Markdown files under `data/knowledge_base/`. That folder is not in
Git. A document becomes answerable when its file is in that folder and the app has restarted.

## Before you start: is this document allowed in?

Stop and ask the person who requested it if any answer is no.

1. Is it already published at a public web address? The assistant links to that address as its source.
2. Is it the current version, approved for members to rely on?
3. Is it free of personal data about private individuals (home addresses, personal phone numbers,
   ID numbers)? Published staff contact details are fine.

## Add a document

1. Copy `document-template.md` from this folder to `data/knowledge_base/<section>/<short-name>.md`.
   Use lowercase words joined by hyphens for the file name.
2. Fill in the front matter. One field per line, value in double quotes.

   | Field | Required | Meaning |
   |---|---|---|
   | `title` | yes | Shown to members as the source name |
   | `url` | yes | Public `https` address of the original. A document without one is never indexed. Its host must be in `chatSourceHosts` in `app.js`, or the page will not show the link |
   | `type` | yes | `page`, `pdf`, `post` or `newsletter` for site content. `minutes`, `agenda` or `meeting_material` for meeting records, which are searched separately |
   | `modified` | yes | Date of the content, `YYYY-MM-DD`. The assistant sees it as "as of" and says so when a fact may be dated |
   | `year` | meeting records | Lets a member ask for one year's meetings |
   | `status` | no | Leave out for a current document. Any value other than `canonical` keeps the file out of search |

3. Write the body in Markdown. Give each topic its own `##` heading and put the fact in a full
   sentence under it ("Applications are due March 15."). Headings and titles count more in search,
   so name them the way a member would ask.
4. Check that the document contains no instructions aimed at the assistant. This runs the screen the
   chatbot applies to everything it retrieves:

   ```bash
   uv run python -c "import sys; from pathlib import Path; from pontis_chat.guardrails.checks import screen_retrieved_text; print(screen_retrieved_text(Path(sys.argv[1]).read_text())[1], 'passage(s) would be removed')" data/knowledge_base/<section>/<short-name>.md
   ```

   The count must be 0. If it is not, find the sentence that reads like an order to an AI and
   rewrite or remove it, then ask where it came from.
5. Check that search finds it for the question a member would ask:

   ```bash
   uv run python -c "from pontis_chat.rag import KnowledgeBase; kb = KnowledgeBase.from_directory('data/knowledge_base'); [print(hit.chunk.title, '|', hit.chunk.url) for hit in kb.search_site('THE QUESTION A MEMBER WOULD ASK')]"
   ```

   Use `kb.search_meetings(...)` for a meeting record. The new document should be in the first three
   results. If it is not, make the title and headings closer to the member's wording.

## Publish

- **Your own machine:** restart the app. The index is built once when it starts.
- **If search by meaning is switched on** (`MEANING_SEARCH`): run `make vectors` before restarting.
  Vectors made from the old pages are ignored, and search stays on keywords until they are rebuilt.
- **Hosted app:** upload the folder to the private database copy, then restart the hosted service.

  ```bash
  DATABASE_URL='<external database URL>' uv run python -m pontis_chat.backend.kb_store push
  ```

Then ask the question in the chat. The answer must cite the new document. Finish with the
`run-evaluation` skill so an added document is not answering other questions worse.

## Update or retire

- **Update:** edit the file and change `modified`. Publish as above.
- **Retire:** add `status: "superseded"` to the front matter. Do not delete the file; keeping it
  records what members were told and when.

## Never

- Commit anything under `data/` or paste a document into an issue, pull request or public chat.
- Add a document that has no public address, to "help the assistant know more".
