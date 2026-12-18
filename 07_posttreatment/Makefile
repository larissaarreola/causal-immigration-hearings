export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW_REWRITE := $(IMM_SCRATCH)/02_rewrite/output
RAW_CLASSIFY := $(IMM_SCRATCH)/03_classify/output
RAW_TREATMENT := $(IMM_SCRATCH)/06_treatment/output
OUT := $(IMM_SCRATCH)/07_posttreatment/output
STAMPS := $(OUT)/.stamps
SRC := src

# First drop, second drop (where 06 wrote its tables), drops used to find late switchers,
# and the drops to process (the last drop). Override: make DROPS=2026-0901
export DROP1 ?= 2026-0301
export DROP2 ?= 2026-0501
export LATE_DROPS ?= 2026-0901
DROPS ?= 2026-0901

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).post)

# This task reads three upstream tasks, so input/ is a folder holding three symlinks:
#   input/02_rewrite    -> 02_rewrite/output    (raw schedule tables, for the attorney variables)
#   input/03_classify   -> 03_classify/output   (last drop's proceeding table; mega master status of later drops)
#   input/06_treatment  -> 06_treatment/output  (tables with G)
input/02_rewrite:
	@test -d '$(RAW_REWRITE)' || { echo "No $(RAW_REWRITE); run the 02_rewrite task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_REWRITE)')" $@

input/03_classify:
	@test -d '$(RAW_CLASSIFY)' || { echo "No $(RAW_CLASSIFY); run the 03_classify task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_CLASSIFY)')" $@

input/06_treatment:
	@test -d '$(RAW_TREATMENT)' || { echo "No $(RAW_TREATMENT); run the 06_treatment task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_TREATMENT)')" $@

# Outcomes of the pairs in the last drop; also needs the mega master tables of the late drops
$(STAMPS)/%.outcomes: $(SRC)/build_outcomes.py \
		$(RAW_CLASSIFY)/B_TblProceeding/%.parquet \
		$(RAW_REWRITE)/case_data/tbl_schedule/%.parquet \
		$(RAW_REWRITE)/case_data/tbl_schedule/$(DROP1).parquet \
		$(foreach l,$(LATE_DROPS),$(RAW_CLASSIFY)/tbl_megamaster/$(l).parquet) \
		$(RAW_TREATMENT)/tbl_treatment_normal/$(DROP2).parquet \
		$(RAW_TREATMENT)/tbl_treatment_nonmega/$(DROP2).parquet \
		| input/02_rewrite input/03_classify input/06_treatment
	mkdir -p $(STAMPS)
	python3 $(SRC)/build_outcomes.py --drop $*
	touch $@

# Join the outcomes onto the two treatment tables (normal and nonmega)
$(STAMPS)/%.post: $(SRC)/join_outcomes.py $(STAMPS)/%.outcomes | input/06_treatment
	python3 $(SRC)/join_outcomes.py --drop $*
	touch $@

# Removes the symlinks and stamps (not the parquets in scratch)
clean:
	rm -f input/02_rewrite input/03_classify input/06_treatment
	rmdir input 2>/dev/null || true
	rm -rf $(STAMPS)