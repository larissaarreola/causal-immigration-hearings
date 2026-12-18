export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW_CLASSIFY := $(IMM_SCRATCH)/03_classify/output
RAW_PRE := $(IMM_SCRATCH)/05_pretreatment/output
OUT := $(IMM_SCRATCH)/06_treatment/output
STAMPS := $(OUT)/.stamps
SRC := src

# First drop (the pretreatment selection) and the drops to process (the second drop).
# Override for another drop: make DROPS=2026-0701
export DROP1 ?= 2026-0301
DROPS ?= 2026-0501

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).treatment)

# This task reads two upstream tasks, so input/ is a folder holding two symlinks:
#   input/03_classify    -> 03_classify/output     (schedule with mega master status, drop 2)
#   input/05_pretreatment -> 05_pretreatment/output (ids catalogue and covariate tables, drop 1)
input/03_classify:
	@test -d '$(RAW_CLASSIFY)' || { echo "No $(RAW_CLASSIFY); run the 03_classify task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_CLASSIFY)')" $@

input/05_pretreatment:
	@test -d '$(RAW_PRE)' || { echo "No $(RAW_PRE); run the 05_pretreatment task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_PRE)')" $@

# Status of the selected pairs in the second drop (latest hearing, mega master or not)
$(STAMPS)/%.status: $(SRC)/build_drop2_status.py $(RAW_CLASSIFY)/tbl_megamaster/%.parquet $(RAW_PRE)/tbl_pre_ids/$(DROP1).parquet | input/03_classify input/05_pretreatment
	mkdir -p $(STAMPS)
	python3 $(SRC)/build_drop2_status.py --drop $*
	touch $@

# Treatment G, court overlap filter and the two output tables
$(STAMPS)/%.treatment: $(SRC)/build_treatment.py $(STAMPS)/%.status $(RAW_PRE)/tbl_pre_normal/$(DROP1).parquet $(RAW_PRE)/tbl_pre_nonmega/$(DROP1).parquet | input/05_pretreatment
	python3 $(SRC)/build_treatment.py --drop $*
	touch $@

# Removes the symlinks and stamps (not the parquets in scratch)
clean:
	rm -f input/03_classify input/05_pretreatment
	rmdir input 2>/dev/null || true
	rm -rf $(STAMPS)