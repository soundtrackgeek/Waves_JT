WAVES_APP_NAME = "Waves"
WAVES_VERSION=`grep -m 1 '__version__' waves/waves_ui/__init__.py | tr -d ' "' | cut -d'=' -f2`
app_path_dist = "dist"

.PHONY: install
install: ## Install the poetry environment and install the pre-commit hooks
	@echo "🚀 Creating virtual environment using pyenv and poetry"
	@poetry install --all-extras --with dev
	@poetry run pre-commit install
	@poetry shell

.PHONY: check
check: ## Run code quality tools.
	@echo "🚀 Checking Poetry lock file consistency with 'pyproject.toml': Running poetry lock --check"
	@poetry check --lock
	@echo "🚀 Linting code: Running pre-commit"
	@poetry run pre-commit run -a
	@echo "🚀 Checking for obsolete dependencies: Running deptry"
	@poetry run deptry .

.PHONY: test
test: ## Test the code with pytest
	@echo "🚀 Testing code: Running pytest"
	@poetry run pytest --doctest-modules

.PHONY: star-history
star-history: ## Copy the star-history chart from the public repo into this tree
	@bash tools/sync_star_history.sh

.PHONY: help
help:
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

.PHONY: gui-waves-windows
gui-waves-windows: ## Build + trim the Waves app (Windows); artifact is dist/waves.dist
	@# Qt 6.11 ships Qt.labs.assetdownloader as a static library only, which
	@# Nuitka cannot process (see tools/prune_static_qml_plugins.py). Prune it
	@# from the build virtualenv first; a no-op on Qt versions without it.
	@poetry run python tools/prune_static_qml_plugins.py
	@poetry run python -m nuitka \
		--file-version=$(WAVES_VERSION) \
		--product-version=$(WAVES_VERSION) \
		--output-filename=$(WAVES_APP_NAME) \
		--product-name=$(WAVES_APP_NAME) \
		waves.py
	@# Strip the Qt modules the QML UI never loads (chiefly a ~210 MB bundled
	@# Chromium), see tools/trim_qt_bundle.sh.
	@bash tools/trim_qt_bundle.sh "$(app_path_dist)/waves.dist"
