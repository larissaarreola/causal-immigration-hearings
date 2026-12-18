export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW_REWRITE := $(IMM_SCRATCH)/02_rewrite/output
RAW_DEDUP := $(IMM_SCRATCH)/04_deduplicate/output
OUT := $(IMM_SCRATCH)/05_pretreatment/output
STAMPS := $(OUT)/.stamps
SRC := src

# Drops to process. Override for another drop: make DROPS=2026-0501
DROPS ?= 2026-0301

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).join)

# This task reads two upstream tasks, so input/ is a folder holding two symlinks:
#   input/02_rewrite     -> 02_rewrite/output      (case table, for the covariates)
#   input/04_deduplicate -> 04_deduplicate/output  (joined schedule-proceeding table)
input/02_rewrite:
	@test -d '$(RAW_REWRITE)' || { echo "No $(RAW_REWRITE); run the 02_rewrite task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_REWRITE)')" $@

input/04_deduplicate:
	@test -d '$(RAW_DEDUP)' || { echo "No $(RAW_DEDUP); run the 04_deduplicate task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_DEDUP)')" $@

# ABSENTIA filter, is_normal and Y_pre; writes the two labeled tables
$(STAMPS)/%.label: $(SRC)/label_pretreatment.py $(RAW_DEDUP)/tbl_schedule_proceeding/%.parquet | input/04_deduplicate
	mkdir -p $(STAMPS)
	python3 $(SRC)/label_pretreatment.py --drop $*
	touch $@

# Join the covariates (case table) and write the ids catalogue
$(STAMPS)/%.join: $(SRC)/join_covariates.py $(RAW_REWRITE)/case_data/A_TblCase/%.parquet $(STAMPS)/%.label | input/02_rewrite
	python3 $(SRC)/join_covariates.py --drop $*
	touch $@

# Removes the symlinks and stamps (not the parquets in scratch)
clean:
	rm -f input/02_rewrite input/04_deduplicate
	rmdir input 2>/dev/null || true
	rm -rf $(STAMPS)