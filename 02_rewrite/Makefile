export IMM_SCRATCH ?= /global/scratch/users/$(USER)/eoir-panel-data
IMPORT_OUTPUT := $(IMM_SCRATCH)/01_import/output
OUTPUTPATH := $(IMM_SCRATCH)/02_rewrite/output
INPUTPATH := input
TMP := $(IMM_SCRATCH)/tmp

STAMP  := $(OUTPUTPATH)/.parquet_done

.PHONY: all clean
all: $(STAMP)

# Convert CSVs to parquet for every drop; reruns if the script changes
$(STAMP): $(INPUTPATH) $(SCRIPT)
	mkdir -p $(OUTPUTPATH)
	mkdir -p $(TMP)
	python3 src/csv_to_parquet.py
	touch $@

# Symlink the whole import output (all drops) to '02_rewrite/input'
$(INPUTPATH):
	@test -d '$(IMPORT_OUTPUT)' || { echo "No $(IMPORT_OUTPUT); run the import task first"; exit 1; }
	ln -sfn "$$(realpath '$(IMPORT_OUTPUT)')" $@

clean:
	rm -f $(INPUTPATH) $(STAMP)