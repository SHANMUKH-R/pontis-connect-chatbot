# Presentation page

The talk as a web page: slides in the left panel, and on three of them a terminal that runs the
project's demos. Type a command, or press Enter to run the one shown.

- **Public page:** https://shanmukh-r.github.io/pontis-connect-chatbot/presentation/
- **From this computer:** `make present`, then http://localhost:8795

## What the terminal runs

| Command | What happens | Where the output comes from |
|---|---|---|
| `make demo-code` | The source check and the planted-instruction screen, step by step | Saved output of `demo/code_demo.py`. It calls no model, so it never changes |
| `make demo-model` | Seven questions, with the safety layers off and then on | **Live** from the backend's `/demo/run`, which calls the real model. If the backend cannot be reached, a real run recorded earlier is shown instead |
| `make demo-model-small` | The same seven on a small open model | A recording. The model runs on a laptop and is too slow to show live |
| `make demo-spanish` | Four questions in Spanish, with the safety layers off and then on | A recording of a real run. The hosted demo route serves the seven main questions only |
| `make demo-search` | Keyword search against keyword and meaning together, on six questions | A recording. The embedding model runs on a laptop, not on the host |
| `make status`, `make check-chat`, `make up` | The live site, backend and database; one real question | Live from the hosted backend |
| `make lint`, `make test`, and the rest | Shows the plain command | These need the repository on a computer |

The badge at the top right of the terminal always says which it is: `live`, with the model's name,
or `recorded`, with the date.

`CASE=4` runs one question, `STEP=1-2` runs part of the code demo, `help` lists everything, `clear`
empties the screen, Esc stops what is running.

## Colours

What was typed is in yellow, replies are in white. SAFETY OFF, REJECTED, a `decline`, and any planted
text are in red; SAFETY ON, ACCEPTED, a fixed reply and every code check that fired are in green;
`dont_know` is in orange.

## Keys

← → change the slide, ↑ ↓ change the tab, Page Up / Page Down (a presenter clicker) walk through
every tab and then the next slide. While the terminal's line holds text or a command is running,
the keys belong to the terminal.

## Live, and why that is safe to leave public

`POST /demo/run` on the backend takes a question **number** and an arm name, and nothing else. The
seven questions and the fictional website are inside the backend (`src/pontis_chat/demo/`), so
nothing a visitor types reaches the model. The demo has its own small budget (300 replies an hour,
1,500 a day), stays out of the staff report and the chat numbers, and can be switched off by
setting `DEMO_ENDPOINT=false` on the host.

Opened from this computer, the page cannot reach the hosted backend (it only accepts the public
page), so `make present` shows recordings. To run it live here, start a backend that accepts this
page, then open the page with its address:

```sh
CORS_ALLOWED_ORIGINS=http://localhost:8795 make serve      # one terminal (needs .env and a database)
make present                                               # another terminal
open "http://localhost:8795/?api=http://localhost:8010"
```

## Files

| File | What it is |
|---|---|
| `index.html`, `app.mjs`, `site.css` | The page, the slide navigation, and the page's own styles |
| `lib/slides.mjs` | The slides, their tabs, and the notes beside the terminal. Edit the talk here |
| `lib/terminal.mjs` | The terminal: the commands it knows and how it colours the output |
| `lib/backend.mjs` | The addresses and the few calls the page makes |
| `recorded/` | `code-demo.json` (rebuild with `python3 presentation/build_recorded.py`), the two recorded model runs (rebuild with `uv run python demo/model_demo.py --json presentation/recorded/model-haiku.json`), `model-spanish.json` (the same with `--set spanish`) and `search-demo.json` (`uv run python demo/search_demo.py --json presentation/recorded/search-demo.json`) |
| `vendor/sesama-ui/` | The interface kit (Sesama UI, MIT licence; see its `LICENSE` and `NOTICE`) |

Replies are written to the screen as plain text, never as markup, because they come from a model
and from the network.
