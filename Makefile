ifndef MIG_ENV
	MIG_ENV = 'local'
endif


ifndef PY
	PY = 3
endif


# TODO: enforce on more paths by default when ready, but limit to base compliant
# ones now. If ENFORCE_CODE_QUALITY_PATHS=diff:origin/next is specified, use a
# diff of changed files compared to origin/next.
ifeq ($(strip $(ENFORCE_CODE_QUALITY_PATHS)),)
	ENFORCE_CODE_QUALITY_PATHS = ./mig/__init__.py ./mig/lib ./tests
else ifeq ($(strip $(ENFORCE_CODE_QUALITY_PATHS)),diff:origin/next)
	override ENFORCE_CODE_QUALITY_PATHS = $(shell git diff --diff-filter=dux --name-only origin/next | grep '.py$$' | xargs)
endif


LOCAL_PYTHON_BIN = './envhelp/lpython'
ifdef PYTHON_BIN
	LOCAL_PYTHON_BIN = $(PYTHON_BIN)
else
	PYTHON_BIN = './envhelp/python3'
endif


ifeq ($(ALLDEPS),1)
	REQS_PATH = ./recommended.txt
else
	REQS_PATH = ./requirements.txt
endif


.PHONY: info
info:
	@echo "Welcome to MiGrid"
	@echo
	@echo "The following should help you get started:"
	@echo
	@echo "'make test'                   - run the test suite (default python 3)"
	@echo "'make test PYVER=X.Y'         - run the test suite (python version X.Y)"
	@echo "'make unittest'               - execute tests locally for development"
	@echo "'make coverage'               - measure coverage of unittests"
	@echo "'make lint-python'            - lint python code (in ENFORCE_CODE_QUALITY_PATHS)"
	@echo "'make lint-fix-python'        - lint and fix python code (in ENFORCE_CODE_QUALITY_PATHS)"
	@echo "'make lint-fix-unsafe-python' - lint and force fix python code (in ENFORCE_CODE_QUALITY_PATHS)"
	@echo "'make secscan-python'         - security scan python code (in ENFORCE_CODE_QUALITY_PATHS)"
	@echo "'make format-python'          - format python code (in ENFORCE_CODE_QUALITY_PATHS)"
	@echo "'make clean'                  - clean up cache and other temporary files"
	@echo "'make distclean'              - clean up completely to pristine state"

.PHONY: help
help: info

.PHONY: fmt
fmt:
	@echo "=== Paths selected for fmt ==="
ifeq ($(ENFORCE_CODE_QUALITY_PATHS),)
	@echo "No Paths selected"
	@exit 0
else
	@echo "  $(ENFORCE_CODE_QUALITY_PATHS)"
endif
ifneq ($(MIG_ENV),'local')
	@echo "unavailable outside local development environment"
	@exit 1
endif
	@make format-python

# NOTE: black and isort use pyproject.toml to temporarily exclude a few paths
.PHONY: format-python
# NOTE: use a single line-extended command to continue even if one part fails
format-python: dependencies
	@FORMATFAIL=0 ; \
	if ! $(LOCAL_PYTHON_BIN) -m black $(ENFORCE_CODE_QUALITY_PATHS); then \
		echo "*** Found black warnings listed above! ***" ; \
		FORMATFAIL=$$((FORMATFAIL+1)) ; \
	fi ; \
	if ! $(LOCAL_PYTHON_BIN) -m isort $(ENFORCE_CODE_QUALITY_PATHS); then \
		echo "*** Found isort warnings listed above! ***" ; \
		FORMATFAIL=$$((FORMATFAIL+1)) ; \
	fi ; \
	if [ $${FORMATFAIL} -gt 0 ]; then \
		echo "*** Finished with $${FORMATFAIL} overall lint errors ***" ; \
	else \
		echo "+++ Finished lint without errors +++" ; \
	fi ; \
	exit $${FORMATFAIL}

.PHONY: lint
# NOTE: use a single line-extended command to continue even if one part fails
lint:
	@echo "=== Paths selected for lint ==="
ifeq ($(ENFORCE_CODE_QUALITY_PATHS),)
	@echo "No Paths selected"
	@exit 0
else
	@echo "  $(ENFORCE_CODE_QUALITY_PATHS)"
endif
ifneq ($(MIG_ENV),'local')
	@echo "unavailable outside local development environment"
	@exit 1
endif
	@LINTFAIL=0 ; \
	echo "=== Checking code style ===" ; \
	if ! make style-check-python; then \
		LINTFAIL=$$((LINTFAIL+1)) ; \
	fi; \
	echo "=== Checking code errors ===" ; \
	if ! make lint-python; then \
		LINTFAIL=$$((LINTFAIL+1)) ; \
	fi ; \
	exit $${LINTFAIL}

# NOTE: black and isort use pyproject.toml to temporarily exclude a few paths
.PHONY: style-check-python
# NOTE: use a single line-extended command to continue even if one part fails
style-check-python: dependencies
	@FORMATFAIL=0 ; \
	if ! $(LOCAL_PYTHON_BIN) -m black $(ENFORCE_CODE_QUALITY_PATHS) --check; then \
		echo "*** Found black warnings listed above! ***" ; \
		FORMATFAIL=$$((FORMATFAIL+1)) ; \
	fi ; \
	if ! $(LOCAL_PYTHON_BIN) -m isort $(ENFORCE_CODE_QUALITY_PATHS) --check-only; then \
		echo "*** Found isort warnings listed above! ***" ; \
		FORMATFAIL=$$((FORMATFAIL+1)) ; \
	fi ; \
	if [ $${FORMATFAIL} -gt 0 ]; then \
		echo "*** Finished with $${FORMATFAIL} overall lint errors ***" ; \
	else \
		echo "+++ Finished lint without errors +++" ; \
	fi ; \
	exit $${FORMATFAIL}

# NOTE: pylint and ruff use pyproject.toml to temporarily exclude a few paths
.PHONY: lint-python
# NOTE: use a single line-extended command to continue even if one part fails
lint-python: dependencies
	@LINTFAIL=0 ; \
	echo "=== Checking for errors with pylint ===" ; \
	if ! $(LOCAL_PYTHON_BIN) -m pylint $(ENFORCE_CODE_QUALITY_PATHS) --errors-only; then \
		echo "*** Found pylint errors listed above! ***" ; \
		LINTFAIL=$$((LINTFAIL+1)) ; \
	else \
		echo "No issues found" ; \
	fi ; \
	echo "=== Checking for errors with ruff ===" ; \
	if ! $(LOCAL_PYTHON_BIN) -m ruff check $(ENFORCE_CODE_QUALITY_PATHS); then \
		echo "*** Found ruff errors listed above! ***" ; \
		LINTFAIL=$$((LINTFAIL+1)) ; \
	fi ; \
	if [ $${LINTFAIL} -gt 0 ]; then \
		echo "*** Finished with $${LINTFAIL} overall lint errors ***" ; \
	else \
		echo "+++ Finished lint without errors +++" ; \
	fi ; \
	exit $${LINTFAIL}

.PHONY: lint-fix-python
lint-fix-python: dependencies
	@$(LOCAL_PYTHON_BIN) -m ruff check --fix $(ENFORCE_CODE_QUALITY_PATHS)

.PHONY: lint-fix-unsafe-python
lint-fix-unsafe-python: dependencies
	@echo
	@echo "Force-fixing lint issues with unsafe flag - please carefuly review!"
	@echo
	@sleep 3
	@$(LOCAL_PYTHON_BIN) -m ruff check --fix --unsafe-fixes $(ENFORCE_CODE_QUALITY_PATHS)

.PHONY: secscan
secscan:
ifneq ($(MIG_ENV),'local')
	@echo "unavailable outside local development environment"
	@exit 1
endif
	@make secscan-python

# NOTE: bandit uses pyproject.toml to temporarily exclude a few paths
.PHONY: secscan-python
secscan-python: dependencies
	@$(LOCAL_PYTHON_BIN) -m bandit -r $(ENFORCE_CODE_QUALITY_PATHS)

.PHONY: clean
clean:
	@rm -f ./envhelp/py3.imageid
	@rm -f ./envhelp/local.depends

.PHONY: distclean
distclean: clean
	@rm -rf ./envhelp/venv
	@rm -rf ./envhelp/output
	@rm -rf ./tests/__pycache__
	@rm -f ./tests/*.pyc

.PHONY: test
test: dependencies testconfig
	@$(PYTHON_BIN) -m unittest discover -s tests/

.PHONY: unittest
unittest: dependencies testconfig
	@$(LOCAL_PYTHON_BIN) -m unittest discover -s tests/

.PHONY: coverage
coverage: dependencies testconfig
	@$(LOCAL_PYTHON_BIN) -m coverage run --source mig,bin,sbin -m unittest \
		discover -s tests/
	@$(LOCAL_PYTHON_BIN) -m coverage lcov
	@$(LOCAL_PYTHON_BIN) -m coverage report

.PHONY: dependencies
dependencies: ./envhelp/venv/pyvenv.cfg ./envhelp/local.depends

.PHONY: testconfig
testconfig: ./envhelp/output/testconfs

./envhelp/output/testconfs:
	@./envhelp/makeconfig test --docker
	@./envhelp/makeconfig test
	@echo "prime any configured templates"
	@$(LOCAL_PYTHON_BIN) -m mig.lib.templates prime \
		-c ./envhelp/output/testconfs-local/MiGserver.conf

ifeq ($(MIG_ENV),'local')
./envhelp/local.depends: $(REQS_PATH) local-requirements.txt
else
./envhelp/local.depends: $(REQS_PATH)
endif
ifeq ($(MIG_ENV),'local')
	@echo "installing development dependencies"
	@$(LOCAL_PYTHON_BIN) -m pip install \
		-r local-requirements.txt
endif
	@echo "installing dependencies from $(REQS_PATH)"
	@$(LOCAL_PYTHON_BIN) -m pip install -r $(REQS_PATH)
ifeq ($(MIG_ENV),'local')
	@echo "installing plugins"
	@$(LOCAL_PYTHON_BIN) -m pip install \
		-r ./mig/install/requirements/migux-requirements.txt
	@echo "running plugins postinstall"
	@$(LOCAL_PYTHON_BIN) ./mig/install/postinstall/migux-postinstall
endif
	@touch ./envhelp/local.depends

./envhelp/venv/pyvenv.cfg:
	@echo "provisioning environment"
	@/usr/bin/env python3 -m venv ./envhelp/venv
	@rm -f ./envhelp/local.depends
	@echo "upgrading venv pip as required for some dependencies"
	@$(LOCAL_PYTHON_BIN) -m pip install --upgrade pip
