# Makefile de Korektor
# ====================
#
# Korektor est une application Flask d'aide à la correction de copies
# manuscrites avec des modèles de langage (LLM).
#
# Prerequis :
#   - Python 3.12 ou plus récent
#   - uv, installé et disponible dans le PATH
#
# Utilisation :
#   make help       Afficher les commandes disponibles
#   make run        Lancer l'application sur http://127.0.0.1:5000
#   make test       Exécuter la suite de tests
#   make compile    Vérifier la syntaxe Python
#   make check      Compiler puis exécuter les tests
#   make coverage   Lancer les tests et afficher la couverture de code
#   make format     Formater le code Python
#   make format-check  Vérifier le formatage sans modifier les fichiers
#
# Les dépendances sont déclarées dans pyproject.toml et gérées par uv.

.DEFAULT_GOAL := help
SHELL=/usr/bin/env /bin/bash

PYTHON := uv run python
PYTEST := uv run pytest
MONBUREAUNUMERIQUE_PASSWORD := $(strip $(shell cat "$(HOME)/.monbureaunumerique_password.key" 2>/dev/null))

# Dernier devoir surveillé (DS) pour lequel les rapports sont générés
# TODO: changer ici quand il faut !
DERNIER_DS := DS-02-MP2I-18-dec-2026
EMAIL_SUBJECT_DERNIER_DS := [MP2I] Rapport individualisé de correction automatisée, pour le DS 2 du 18/12/2026 - expérimental.


.PHONY: help run test coverage compile check format format-check

help: ## Affiche les commandes disponibles
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-14s\033[0m %s\n", $$1, $$2}'

run: ## Lance l'application Flask
	$(PYTHON) correct_ai/app.py

dry_send_emails:
	$(PYTHON) ./send_pdf_summary_by_email.py --dry-run --delay 1 --sender lilian.besson@monbureaunumerique.fr --smtp-password "$(MONBUREAUNUMERIQUE_PASSWORD)" --smtp-user lilian.besson@monbureaunumerique.fr --smtp-port 587 --smtp-host mail.monbureaunumerique.fr --csv ./$(DERNIER_DS)/liste-etudiants.csv --subject "$(EMAIL_SUBJECT_DERNIER_DS)" --body-file ./corps_mail.txt --pdf-pattern "Rapport_court_copie_{copy_id:02d}.pdf" --pdf-dir ./$(DERNIER_DS)/exports_pdf/

send_emails:
	$(PYTHON) ./send_pdf_summary_by_email.py --delay 1 --sender lilian.besson@monbureaunumerique.fr --smtp-password "$(MONBUREAUNUMERIQUE_PASSWORD)" --smtp-user lilian.besson@monbureaunumerique.fr --smtp-port 587 --smtp-host mail.monbureaunumerique.fr --csv ./$(DERNIER_DS)/liste-etudiants.csv --subject "$(EMAIL_SUBJECT_DERNIER_DS)" --body-file ./corps_mail.txt --pdf-pattern "Rapport_court_copie_{copy_id:02d}.pdf" --pdf-dir ./$(DERNIER_DS)/exports_pdf/

test: ## Lance tous les tests
	$(PYTEST) tests

coverage: ## Lance les tests et affiche la couverture de code
	uv run --with coverage coverage run -m pytest tests -q
	uv run --with coverage coverage report -m

compile: ## Compile les sources et les tests pour vérifier leur syntaxe
	$(PYTHON) -m compileall -q correct_ai tests

check: compile test ## Compile puis lance les tests

format: ## Formate le code Python (avec black)
# 	-uv run isort correct_ai tests
	uv run black correct_ai tests

format-check: ## Vérifie le formatage sans modifier les fichiers
# 	-uv run isort --check-only correct_ai tests
	uv run black --check correct_ai tests
