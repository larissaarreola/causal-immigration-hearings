export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW := $(IMM_SCRATCH)/02_rewrite/output
OUT := $(IMM_SCRATCH)/03_classify/output
STAMPS := $(OUT)/.stamps
INPUTPATH := input
SRC := src

# Drops to classify. Override for one drop: make DROPS=2026-0301
# we are skipping drop 0701 because of the project layout
DROPS ?= 2026-0301 2026-0501 2026-0901

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).megamaster $(STAMPS)/$(d).proceeding)

# Symlink 02_rewrite's output to '03_classify/input'
$(INPUTPATH):
	@test -d '$(RAW)' || { echo "No $(RAW); run the 02_rewrite task first"; exit 1; }
	ln -sfn "$$(realpath '$(RAW)')" $@

# Lead/rider pairs for one drop (recasts tbl_Lead_Rider)
$(STAMPS)/%.lead_rider: $(SRC)/build_lead_rider.py $(SRC)/recast.py | $(INPUTPATH)
	mkdir -p $(STAMPS)
	python3 $(SRC)/build_lead_rider.py --drop $*
	touch $@

# Filtered schedule for one drop (recasts tbl_schedule)
$(STAMPS)/%.schedule: $(SRC)/build_schedule.py $(SRC)/recast.py | $(INPUTPATH)
	mkdir -p $(STAMPS)
	python3 $(SRC)/build_schedule.py --drop $*
	touch $@

# Typed proceeding table for one drop (not used by the mega master step)
$(STAMPS)/%.proceeding: $(SRC)/build_proceeding.py $(SRC)/recast.py | $(INPUTPATH)
	mkdir -p $(STAMPS)
	python3 $(SRC)/build_proceeding.py --drop $*
	touch $@

# Mega master status for one drop; needs both intermediate outputs
$(STAMPS)/%.megamaster: $(SRC)/build_megamaster.py $(STAMPS)/%.lead_rider $(STAMPS)/%.schedule
	python3 $(SRC)/build_megamaster.py --drop $*
	touch $@

# Removes the symlink and stamps (not the parquets in scratch)
clean:
	rm -f $(INPUTPATH)
	rm -rf $(STAMPS)