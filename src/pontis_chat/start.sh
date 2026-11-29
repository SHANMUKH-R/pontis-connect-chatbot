#!/bin/sh
# Container start: bring the database schema up to date, fetch the private knowledge base
# from the database, then serve. A failure in the first two steps stops the container, so a
# broken deploy is visible instead of serving a chatbot that cannot answer.
set -e

alembic -c src/pontis_chat/alembic.ini upgrade head
python -m pontis_chat.backend.kb_store pull

# Hosts tell the container which port to listen on through PORT.
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}"
