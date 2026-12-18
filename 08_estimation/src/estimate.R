#!/usr/bin/env Rscript
# 08_estimation/src/estimate.R
#
# Estimates the effect of being swept into a mega master (G) on the post outcomes, with the
# models in estimation_lib.R, for the normal and nonmega samples, with and without late
# switchers. Reads the 07_posttreatment tables and writes, under scratch/08_estimation/output/:
#   results/<drop>.csv            estimates, standard errors and confidence intervals
#   results/overlap_<drop>.csv    propensity score overlap summary
#   results/report_<drop>.md      readable tables and how to read them
#   figures/<drop>/overlap_*.png  propensity score histograms by G
#   build_json/estimate/<drop>.json
#
# Usage: Rscript src/estimate.R --drop 2026-0901
# Environment: BOOT_B (bootstrap draws for M3, default 200), IMM_SCRATCH, SLURM_CPUS_PER_TASK.
#
# Date: Dec, 2026.

suppressPackageStartupMessages({
  library(data.table)
  library(fixest)
  library(ggplot2)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = FALSE)
script_path <- sub("^--file=", "", grep("^--file=", args, value = TRUE)[1])
src_dir <- dirname(normalizePath(script_path))
task_dir <- dirname(src_dir)

user_args <- commandArgs(trailingOnly = TRUE)
i <- match("--drop", user_args)
if (is.na(i) || i == length(user_args)) stop("usage: Rscript src/estimate.R --drop 2026-0901")
drop <- user_args[i + 1L]
if (!grepl("^[0-9]{4}-[0-9]{4}$", drop)) stop("--drop must look like 2026-0901, got: ", drop)

scratch <- Sys.getenv("IMM_SCRATCH",
                      file.path("/global/scratch/users", Sys.getenv("USER"), "eoir-panel-data"))
in_dir <- file.path(task_dir, "input", "07_posttreatment")
out_dir <- file.path(scratch, basename(task_dir), "output")

setFixest_nthreads(as.integer(Sys.getenv("SLURM_CPUS_PER_TASK", "1")))
source(file.path(src_dir, "estimation_lib.R"))

run_estimation(drop, in_dir, out_dir, b = as.integer(Sys.getenv("BOOT_B", "200")))