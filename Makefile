# Cibles principales (équivalent : uv run python tasks.py <cible>)
.PHONY: install test lint demo eval eval-quick eval-report serve tools reset truth

install:
	uv sync

test lint demo eval eval-quick eval-report serve tools reset truth:
	uv run python tasks.py $@
