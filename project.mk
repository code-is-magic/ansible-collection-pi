# Seeded by template-core. The established collection and its controller stay at root.
ANSIBLE_COLLECTION := .
ANSIBLE_CORE_VERSIONS := 2.22

# Project tools have their own pinned controller environment and local Docker test.
HOST_TARGETS += controller-setup controller-check setup-dev check-full ci molecule collection collection-release
PYTHON ?= .venv/bin/python
.PHONY: controller-setup controller-check setup-dev check-full ci molecule collection collection-release

controller-setup: ## install the project's locked controller dependencies
	@command -v uv >/dev/null || { echo 'Missing uv' >&2; exit 1; }
	@test -x .venv/bin/python || uv venv --no-python-downloads --python 3.14 .venv
	uv pip install --no-python-downloads --python .venv/bin/python -r requirements.txt

setup-dev: controller-setup ## include the pinned Molecule scenarios
	uv pip install --no-python-downloads --python .venv/bin/python -r requirements-dev.txt

collection: ## build and install the project archive from tracked files
	@test -x "$(PYTHON)" || { echo 'Run make setup-dev' >&2; exit 1; }
	"$(PYTHON)" tools/collection.py

collection-release: ## verify and build the reproducible complete archive from a clean revision
	@test -x "$(PYTHON)" || { echo 'Run make setup-dev' >&2; exit 1; }
	"$(PYTHON)" tools/collection.py --release

controller-check check-full: collection ## check the controller and dashboard, with Docker for check-full
	"$(PYTHON)" tools/check.py $(if $(filter check-full,$@),--docker)

molecule: collection ## exercise local workspaces and validate release inputs
	"$(PYTHON)" tools/role_tests.py

ci: controller-check molecule ## run the independent controller and application gate
