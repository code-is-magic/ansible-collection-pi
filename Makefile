PYTHON ?= .venv/bin/python

.PHONY: help setup check check-full
help:
	@echo "make collection-release  Rebuild a clean revision and its SHA-256 sidecar"
	@echo "make collection  Build, verify and install the local collection"
	@echo "make ansible-check  Run the collection and controller checks"
	@echo "make setup-dev   Include project-local Molecule"
	@echo "make molecule    Run the offline role scenarios"
	@echo "make ci          Run the controller, dashboard and role checks"
	@echo 'make setup       Create the local Python environment with uv and existing Python 3.14'
	@echo 'make check       Validate inventory, plays, scripts, tests and dashboard build'
	@echo 'make check-full  Include isolated Docker routing with local ARM64 images'

setup:
	@command -v uv >/dev/null || { echo 'Missing uv for project dependencies' >&2; exit 1; }
	@test -x .venv/bin/python || uv venv --no-python-downloads --python 3.14 .venv
	uv pip install --no-python-downloads --python .venv/bin/python -r requirements.txt

check check-full:
	@test -x "$(PYTHON)" || { echo 'Missing project Python. Run make setup or set PYTHON to the venv interpreter path.' >&2; exit 1; }
	"$(PYTHON)" tools/check.py $(if $(filter check-full,$@),--docker)

.PHONY: setup-dev molecule ci
setup-dev: setup
	uv pip install --no-python-downloads --python .venv/bin/python -r requirements-dev.txt

molecule:
	@test -x "$(PYTHON)" || { echo 'Missing project Python. Run make setup-dev.' >&2; exit 1; }
	"$(PYTHON)" tools/role_tests.py

ci: check molecule

.PHONY: collection ansible-build ansible-check
collection ansible-build:
	@test -x "$(PYTHON)" || { echo 'Missing project Python. Run make setup.' >&2; exit 1; }
	"$(PYTHON)" tools/collection.py

check check-full molecule: collection

.PHONY: collection-release
collection-release:
	@test -x "$(PYTHON)" || { echo 'Missing project Python. Run make setup.' >&2; exit 1; }
	"$(PYTHON)" tools/collection.py --release

ansible-check: ci
