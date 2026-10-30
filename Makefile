# Junto: setup, controlli e avvio.
# Uso su bash UCRT64, dalla root del repo:
#   make                 avvia l'app (setup + controlli automatici)
#   make help            elenco dei comandi
#
# Il venv (.venv) viene creato e le dipendenze installate solo quando servono,
# senza attivare nulla a mano: il Makefile usa sempre il python del venv.

SHELL := bash
.DEFAULT_GOAL := run

# Interprete usato per creare il venv (es. make PYTHON="python").
# Attenzione: make tiene gli spazi prima di un commento in coda, quindi i commenti vanno su righe a parte.
PYTHON ?= py -3.12
PORT   ?= 8520
# Venv da usare (es. make VENV=.junto_venv per riusare quello esistente).
VENV   ?= .venv

ifneq ($(findstring _NT,$(shell uname -s)),)
VENV_BIN := $(VENV)/Scripts
else
VENV_BIN := $(VENV)/bin
endif
PY := $(VENV_BIN)/python

# Marcatori dentro il venv: se il venv viene cancellato, spariscono anche loro.
VENV_OK := $(VENV)/.created
DEPS_OK := $(VENV)/.deps
TEST_OK := $(VENV)/.pytest

.PHONY: run setup check db down test reinstall help

run: check ## avvia l'app (porta 8520, o make PORT=...)
	$(PY) -m streamlit run ui/app.py --server.port $(PORT)

setup: $(DEPS_OK) ## crea il venv e installa le dipendenze (solo se servono)

check: setup db ## controlli: .env, porta, Ollama, PostgreSQL
	$(PY) tools/preflight.py $(PORT)

db: ## avvia PostgreSQL (Docker) e attende che sia pronto
	docker compose up -d --wait

down: ## ferma PostgreSQL (i dati restano nel volume)
	docker compose down

test: $(TEST_OK) ## esegue pytest
	$(PY) -m pytest

reinstall: ## reinstalla le dipendenze da zero
	rm -f $(DEPS_OK) $(TEST_OK)
	$(MAKE) setup

help: ## mostra questo elenco
	@awk -F'## ' '/^[a-zA-Z_-]+:.*## /{split($$1,a,":"); printf "  %-12s %s\n", a[1], $$2}' $(MAKEFILE_LIST)

$(VENV_OK):
	$(PYTHON) -m venv $(VENV)
	@touch $@

$(DEPS_OK): requirements.txt | $(VENV_OK)
	$(PY) -m pip install --disable-pip-version-check -r requirements.txt
	@touch $@

$(TEST_OK): | $(VENV_OK)
	$(PY) -m pip install --disable-pip-version-check "pytest>=8.0"
	@touch $@
