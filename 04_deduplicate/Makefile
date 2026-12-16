export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW := $(IMM_SCRATCH)/03_classify/output
OUT := $(IMM_SCRATCH)/04_deduplicate/output
STAMPS := $(OUT)/.stamps
INPUTPATH := input

# Drops to process. Override for another drop: make DROPS=2026-0501
DROPS ?= 2026-0301

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).join)

# Symlink 03_classify's output to '04_deduplicate/input'
$(INPUTPATH):
	@test -d '$(RAW)' || { echo "No $(RAW); run the 03_classify task first"; exit 1; }
	ln -sfn "$$(realpath '$(RAW)')" $@

# Latest hearing per case-proceeding pair, after the drop date (from the mega master table)
$(STAMPS)/%.schedule: src/dedupe_schedule.py $(RAW)/tbl_megamaster/%.parquet | $(INPUTPATH)
	mkdir -p $(STAMPS)
	python3 src/dedupe_schedule.py --drop $*
	touch $@

# Open proceedings (no completion date)
$(STAMPS)/%.proceeding: src/dedupe_proceeding.py $(RAW)/B_TblProceeding/%.parquet | $(INPUTPATH)
	mkdir -p $(STAMPS)
	python3 src/dedupe_proceeding.py --drop $*
	touch $@

# Inner join of both; needs both intermediate outputs
$(STAMPS)/%.join: src/join_sched_proc.py $(STAMPS)/%.schedule $(STAMPS)/%.proceeding
	python3 src/join_sched_proc.py --drop $*
	touch $@

# Removes the symlink and stamps (not the parquets in scratch)
clean:
	rm -f $(INPUTPATH)
	rm -rf $(STAMPS)