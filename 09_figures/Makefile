export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
RAW_CLASSIFY := $(IMM_SCRATCH)/03_classify/output
RAW_TREATMENT := $(IMM_SCRATCH)/06_treatment/output
RAW_POST := $(IMM_SCRATCH)/07_posttreatment/output
RAW_ESTIMATION := $(IMM_SCRATCH)/08_estimation/output
OUT := $(IMM_SCRATCH)/09_figures/output
STAMPS := $(OUT)/.stamps
SRC := src

# The three drops of the design, and the first month shown in figure 1 ("auto" starts a
# year before the first mega master month, or give a date such as 2025-01-01).
export DROP1 ?= 2026-0301
export DROP2 ?= 2026-0501
export LAST_DROP ?= 2026-0901
export PLOT_FROM ?= auto

.PHONY: all summaries figures clean
all: figures

# Two steps. `make summaries` aggregates the big tables into small csv files (heavy: run it
# through the sbatch). `make figures` only reads small files, so it is quick and can be
# rerun on its own as often as needed, for example after changing a plot.
summaries: $(STAMPS)/summaries
figures: $(STAMPS)/figures

# input/ holds one symlink per upstream task
#   input/03_classify, input/07_posttreatment   (big tables, read by summarize.py)
#   input/06_treatment, input/08_estimation     (small csv / json, read by figures.R)
input/03_classify:
	@test -d '$(RAW_CLASSIFY)' || { echo "No $(RAW_CLASSIFY); run the 03_classify task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_CLASSIFY)')" $@

input/06_treatment:
	@test -d '$(RAW_TREATMENT)' || { echo "No $(RAW_TREATMENT); run the 06_treatment task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_TREATMENT)')" $@

input/07_posttreatment:
	@test -d '$(RAW_POST)' || { echo "No $(RAW_POST); run the 07_posttreatment task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_POST)')" $@

input/08_estimation:
	@test -d '$(RAW_ESTIMATION)' || { echo "No $(RAW_ESTIMATION); run the 08_estimation task first"; exit 1; }
	mkdir -p input
	ln -sfn "$$(realpath '$(RAW_ESTIMATION)')" $@

# Small summary csv files (python + duckdb)
$(STAMPS)/summaries: $(SRC)/summarize.py $(RAW_CLASSIFY)/tbl_megamaster/$(DROP1).parquet \
		$(RAW_CLASSIFY)/tbl_megamaster/$(LAST_DROP).parquet \
		$(RAW_POST)/tbl_post_normal/$(LAST_DROP).parquet $(RAW_POST)/tbl_post_nonmega/$(LAST_DROP).parquet \
		| input/03_classify input/07_posttreatment
	mkdir -p $(STAMPS)
	python3 $(SRC)/summarize.py
	touch $@

# Figures and tables (R + ggplot2); reruns when the scripts, summaries or results change
$(STAMPS)/figures: $(SRC)/figures.R $(SRC)/figures_lib.R $(STAMPS)/summaries \
		$(RAW_ESTIMATION)/results/$(LAST_DROP).csv | input/06_treatment input/07_posttreatment input/08_estimation
	mkdir -p $(STAMPS)
	Rscript $(SRC)/figures.R
	touch $@

# Removes the symlinks and stamps (not the figures, tables or summaries in scratch)
clean:
	rm -f input/03_classify input/06_treatment input/07_posttreatment input/08_estimation
	rmdir input 2>/dev/null || true
	rm -rf $(STAMPS)