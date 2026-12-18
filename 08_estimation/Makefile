export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW_POST := $(IMM_SCRATCH)/07_posttreatment/output
OUT := $(IMM_SCRATCH)/08_estimation/output
STAMPS := $(OUT)/.stamps
SRC := src

# Drops to process (the last drop) and bootstrap draws for model 3.
# Override: make DROPS=2026-0901 BOOT_B=500
export BOOT_B ?= 200
DROPS ?= 2026-0901

# Stamps are intermediate targets of the pattern rules below; keep them
.SECONDARY:

.PHONY: all clean
all: $(foreach d,$(DROPS),$(STAMPS)/$(d).estimate)

# Symlink 07_posttreatment's output to '08_estimation/input/07_posttreatment'
input/07_posttreatment:
	@test -d '$(RAW_POST)' || { echo "No $(RAW_POST); run the 07_posttreatment task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_POST)')" $@

# Models 1-4 for one drop; reruns if the scripts or the input tables change
$(STAMPS)/%.estimate: $(SRC)/estimate.R $(SRC)/estimation_lib.R \
		$(RAW_POST)/tbl_post_normal/%.parquet $(RAW_POST)/tbl_post_nonmega/%.parquet \
		| input/07_posttreatment
	mkdir -p $(STAMPS)
	Rscript $(SRC)/estimate.R --drop $*
	touch $@

# Removes the symlink and stamps (not the results in scratch)
clean:
	rm -f input/07_posttreatment
	rmdir input 2>/dev/null || true
	rm -rf $(STAMPS)