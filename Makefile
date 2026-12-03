# One command per job. `make` or `make help` lists them all.
#
# Each target runs the plain command shown under it, so the Makefile is also the list of commands.
# Addresses of personal dashboards (Render, Supabase, hosted Grafana) differ per person: put yours in
# Makefile.local, which git ignores. Example:
#     GRAFANA_URL  = https://<your-stack>.grafana.net
#     RENDER_URL   = https://dashboard.render.com/web/<your-service-id>
#     SUPABASE_URL = https://supabase.com/dashboard/project/<your-project>/editor

SITE_URL      ?= https://shanmukh-r.github.io/pontis-connect-chatbot/
BACKEND_URL   ?= https://pontis-chat.onrender.com
REPO_URL      ?= https://github.com/SHANMUKH-R/pontis-connect-chatbot
BOARD_URL     ?= https://github.com/users/SHANMUKH-R/projects/1
RENDER_URL    ?= https://dashboard.render.com/
SUPABASE_URL  ?= https://supabase.com/dashboard/projects
GRAFANA_URL   ?=
LOCAL_GRAFANA ?= http://127.0.0.1:3000
LOCAL_PORT    ?= 8010
PRESENT_PORT  ?= 8795
QUESTION      ?= What does CONNECT do?
SMALL_MODEL     ?= qwen3.5:4b
SMALL_MODEL_URL ?= http://127.0.0.1:11434/v1

-include Makefile.local

OPEN := $(shell command -v open || command -v xdg-open || echo echo)
MONITORING := docker compose -f monitoring/docker-compose.yaml
DATABASE := docker compose --env-file .env -f src/pontis_chat/compose.yaml

.DEFAULT_GOAL := help
.PHONY: help install fmt fmt-check lint test check \
        docker-check docker-up db-up db-down grafana-up grafana-down grafana-status grafana-open serve local-up \
        wake up status check-site check-backend check-db check-chat check-grafana \
        open-site open-report open-grafana open-grafana-logs open-render open-supabase open-board open-repo \
        demo demo-code demo-model demo-model-small demo-spanish demo-search present open-presentation \
        vectors check-search

help: ## List every command
	@awk 'BEGIN {FS = ":.*## "} /^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)} /^[a-zA-Z_-]+:.*## / {printf "  make %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo

##@ Code quality

install: ## Install the project and its development tools
	uv sync --group dev

fmt: ## Reformat the Python files in place
	uv run ruff format .

fmt-check: ## Show which files `make fmt` would change, without changing them
	uv run ruff format --check .

lint: ## Check the code for mistakes
	uv run ruff check .

test: ## Run the tests (the database tests are skipped without a test database)
	uv run pytest -q

check: lint test ## Lint, then test

##@ Search by meaning (optional, on this computer)

vectors: ## Build the passage vectors that search by meaning reads (needs Ollama with bge-m3). Run again after the pages change
	uv run python -m pontis_chat.rag.build_vectors --kb data/knowledge_base --out data/vectors

check-search: ## Compare keyword, fallback and merged search on the test questions (no model; needs `make vectors`)
	uv run python eval/search_modes.py --tests data/test_questions.jsonl

##@ Docker and local services

docker-check: ## Say whether Docker is running
	@docker info >/dev/null 2>&1 && echo "Docker is running." || { echo "Docker is not running. Start it with: make docker-up"; exit 1; }

docker-up: ## Start Docker Desktop if it is not running, and wait until it is ready
	@docker info >/dev/null 2>&1 && echo "Docker is already running." || { \
	  echo "Starting Docker..."; $(OPEN) -a Docker; \
	  for i in $$(seq 1 60); do docker info >/dev/null 2>&1 && break; sleep 2; done; \
	  docker info >/dev/null 2>&1 && echo "Docker is running." || { echo "Docker did not start within two minutes."; exit 1; }; }

db-up: docker-check ## Start the local database (needs .env)
	$(DATABASE) up -d --wait

db-down: ## Stop the local database
	$(DATABASE) down

grafana-up: docker-check ## Start local monitoring: collector, Prometheus, Loki and Grafana
	$(MONITORING) up -d
	@for i in $$(seq 1 30); do curl -sf $(LOCAL_GRAFANA)/api/health >/dev/null && break; sleep 2; done
	@curl -sf $(LOCAL_GRAFANA)/api/health >/dev/null && echo "Grafana is up: $(LOCAL_GRAFANA)" || { echo "Grafana did not answer at $(LOCAL_GRAFANA)"; exit 1; }

grafana-down: ## Stop local monitoring
	$(MONITORING) down

grafana-status: ## Show the local monitoring containers and whether Grafana answers
	$(MONITORING) ps
	@curl -sf -o /dev/null -w "Grafana health: %{http_code}\n" $(LOCAL_GRAFANA)/api/health || echo "Grafana is not answering at $(LOCAL_GRAFANA)"

grafana-open: ## Open the two local dashboards
	$(OPEN) $(LOCAL_GRAFANA)/d/pontis-metrics
	$(OPEN) $(LOCAL_GRAFANA)/d/pontis-logs

serve: ## Run the backend on this computer, sending metrics and logs to local monitoring (needs .env and a database)
	OTEL_ENABLED=true OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:4318 uv run uvicorn main:app --port $(LOCAL_PORT)

local-up: docker-up grafana-up grafana-open ## Docker, local monitoring and its dashboards in one go

##@ The live system

wake: ## Wake the hosted backend (the free host sleeps when idle; this can take up to two minutes)
	curl -s -o /dev/null -w "backend %{http_code} in %{time_total}s\n" --max-time 150 $(BACKEND_URL)/health

up: wake status open-site open-presentation open-report open-grafana open-grafana-logs open-render open-supabase open-board ## Wake the backend, check everything, then open every live page

status: check-site check-backend check-db check-grafana ## Check the site, the backend, the database and hosted Grafana

check-site: ## Is the public page answering?
	curl -s -o /dev/null -w "site      %{http_code} in %{time_total}s\n" --max-time 30 $(SITE_URL)

check-backend: ## Is the hosted backend answering?
	curl -s -o /dev/null -w "backend   %{http_code} in %{time_total}s\n" --max-time 150 $(BACKEND_URL)/health

check-db: ## Can the hosted backend reach its database?
	curl -s -w "  database %{http_code} in %{time_total}s\n" --max-time 30 $(BACKEND_URL)/health/db

check-chat: ## Ask the live assistant one question (this adds a row to the staff report). QUESTION="..." to change it
	@curl -s --max-time 90 -w '\n%{http_code} %{time_total}' -X POST -H 'Content-Type: application/json' \
	  -d "$$(python3 -c 'import json,sys; print(json.dumps({"question": sys.argv[1], "history": []}))' "$(QUESTION)")" \
	  $(BACKEND_URL)/chat | python3 demo/show_reply.py

check-grafana: ## Is hosted Grafana answering? (set GRAFANA_URL in Makefile.local)
	@if [ -n "$(GRAFANA_URL)" ]; then curl -s -o /dev/null -w "grafana   %{http_code} in %{time_total}s\n" --max-time 30 $(GRAFANA_URL)/api/health; \
	  else echo "grafana   not set (add GRAFANA_URL to Makefile.local)"; fi

open-site: ## Open the public page with the chat
	$(OPEN) $(SITE_URL)

open-presentation: ## Open the public presentation page, with the demo terminal (live replies)
	$(OPEN) $(SITE_URL)presentation/

open-report: ## Open the staff report (asks for the staff password)
	$(OPEN) $(BACKEND_URL)/report

open-grafana: ## Open the hosted health and performance dashboard (sign in first)
	@if [ -n "$(GRAFANA_URL)" ]; then echo "$(OPEN) $(GRAFANA_URL)/d/pontis-metrics"; $(OPEN) $(GRAFANA_URL)/d/pontis-metrics; \
	  else echo "GRAFANA_URL is not set; opening the local dashboard instead."; $(OPEN) $(LOCAL_GRAFANA)/d/pontis-metrics; fi

open-grafana-logs: ## Open the hosted logs dashboard (sign in first)
	@if [ -n "$(GRAFANA_URL)" ]; then echo "$(OPEN) $(GRAFANA_URL)/d/pontis-logs"; $(OPEN) $(GRAFANA_URL)/d/pontis-logs; \
	  else echo "GRAFANA_URL is not set; opening the local dashboard instead."; $(OPEN) $(LOCAL_GRAFANA)/d/pontis-logs; fi

open-render: ## Open the host's dashboard (deploys and logs)
	$(OPEN) $(RENDER_URL)

open-supabase: ## Open the database's dashboard
	$(OPEN) $(SUPABASE_URL)

open-board: ## Open the kanban board
	$(OPEN) $(BOARD_URL)

open-repo: ## Open the repository
	$(OPEN) $(REPO_URL)

##@ Demos

demo-code: ## Code demo: the source check and the planted-instruction screen (no model, no internet)
	python3 demo/code_demo.py --step

demo-model: ## Model demo: the same questions with the safety layers off and on (calls the model in .env). ARGS="--case 2" for one
	uv run python demo/model_demo.py --step $(ARGS)

demo-model-small: ## The same model demo on a small model running on this computer through Ollama (slower, wider gap)
	LLM_PROVIDER=openai_compatible LLM_BASE_URL=$(SMALL_MODEL_URL) LLM_MODEL=$(SMALL_MODEL) LLM_API_KEY=local-model-no-key \
	  uv run python demo/model_demo.py --step $(ARGS)

demo-spanish: ## Model demo in Spanish: answered in English, checked, then translated; safety off and on. ARGS="--case 4" for one
	uv run python demo/model_demo.py --set spanish --step $(ARGS)

demo-search: ## Search demo: keyword search against keyword and meaning together (no model; needs Ollama with bge-m3)
	uv run python demo/search_demo.py --step $(ARGS)

demo: demo-code demo-model ## Both demos, one after the other

present: ## Serve the presentation page from this computer and open it (works offline, with recorded replies). Ctrl+C stops it
	@echo "Presentation: http://localhost:$(PRESENT_PORT)   (Ctrl+C to stop)"
	@(sleep 1; $(OPEN) http://localhost:$(PRESENT_PORT)) &
	python3 -m http.server $(PRESENT_PORT) --bind 127.0.0.1 --directory presentation
