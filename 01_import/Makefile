export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data

# Which snapshot to use (override: make import VERSION=2026-0701)
VERSION ?= 2026-0901
ZIP := EOIR Case Data $(VERSION).zip
OUTPUTPATH := $(IMM_SCRATCH)/01_import/output
ZIPPATH := $(IMM_SCRATCH)/$(ZIP)
TMP := $(IMM_SCRATCH)/tmp
EXTRACT := $(OUTPUTPATH)/$(VERSION)
VERSIONS ?= 2026-0301 2026-0501 2026-0701 2026-0901

# Hugging Face (only used when DOWNLOAD=1 or via `make download_hf`)
HF_REPO  ?= larissaarreola/eoir-panel-data
HF_TYPE ?= dataset
DOWNLOAD ?= 0
FORCE ?= 0

.DEFAULT_GOAL := help
.PHONY: help import download_hf check_zip clean_output import_all check check_all

help: ## Show this help
	@echo "Usage: make <target> [VAR=value ...]"
	@echo ""
	@echo "Targets:"
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  %-14s %s\n", $$1, $$2}'
	@echo ""
	@echo "Variables (current values):"
	@echo "  VERSION      $(VERSION)    (snapshot, e.g. 2026-0301, 2026-0501, 2026-0701, 2026-0901)"
	@echo "  DOWNLOAD     $(DOWNLOAD)    (1 = fetch from Hugging Face first)"
	@echo "  FORCE        $(FORCE)    (1 = re-download even if the zip already exists)"
	@echo "  HF_REPO      $(HF_REPO)"
	@echo "  OUTPUTPATH   $(OUTPUTPATH)"
	@echo ""
	@echo "Examples:"
	@echo "  make import                          # use zip already in scratch"
	@echo "  make import VERSION=2026-0701        # use a different snapshot"
	@echo "  make import DOWNLOAD=1               # download from HF if missing, then import"
	@echo "  make download_hf VERSION=2026-0501   # download only"

# Download is optional: only becomes a prerequisite when DOWNLOAD=1
ifeq ($(DOWNLOAD),1)
import: download_hf
endif

check: ## Re-run check_tables.py on an already-extracted version (no unzip)
	python3 src/check_tables.py "$(EXTRACT)"

check_all: ## Re-run check_tables.py on every version in VERSIONS
	@for v in $(VERSIONS); do \
		$(MAKE) --no-print-directory check VERSION=$$v || exit 1; \
	done

import: check_zip ## Unzip the snapshot and run check_tables.py
	mkdir -p "$(EXTRACT)" "$(TMP)"
	unzip -quo "$(ZIPPATH)" -d "$(EXTRACT)"
	python3 src/check_tables.py "$(EXTRACT)"

import_all: ## Run import for every version in VERSIONS
	@for v in $(VERSIONS); do \
		echo "=== $$v ==="; \
		$(MAKE) --no-print-directory import VERSION=$$v || exit 1; \
	done

download_hf: | $(OUTPUTPATH) ## Download the snapshot zip from Hugging Face
	@if [ -f "$(ZIPPATH)" ] && [ "$(FORCE)" != "1" ]; then \
		echo "Found $(ZIPPATH), skipping download (use FORCE=1 to re-download)"; \
	else \
		hf download "$(HF_REPO)" "$(ZIP)" --repo-type $(HF_TYPE) --local-dir "$(OUTPUTPATH)"; \
	fi
	@# For private repos: export HF_TOKEN=... or run `hf auth login` first

check_zip:
	@test -f "$(ZIPPATH)" || { \
		echo "ERROR: $(ZIPPATH) not found."; \
		echo "Put it there, or run: make import DOWNLOAD=1"; \
		exit 1; }

# Create output/ once (order-only, so its timestamp never triggers re-runs)
$(OUTPUTPATH):
	mkdir -p $@

clean_output: ## Delete extracted version folders (keeps the zips)
	rm -rf $(OUTPUTPATH)/20*/