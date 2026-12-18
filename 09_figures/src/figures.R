#!/usr/bin/env Rscript
# 09_figures/src/figures.R
#
# Draws the figures and builds the tables for the report, with ggplot2. Reads only small
# files: the summaries written by summarize.py and the csv / json files that 06, 07 and 08
# already write. Nothing here is heavy, so it can be rerun on its own (make figures).
#
# Writes under scratch/09_figures/output/:
#   figures/<name>.pdf and .png     (7 figures, see figures_lib.R)
#   tables/<name>.csv, .md, .tex    (3 tables)
#
# Usage: Rscript src/figures.R
# Environment: DROP1, DROP2, LAST_DROP, PLOT_FROM ("auto" or a date such as 2025-01-01: first
# month shown in figure 1), IMM_SCRATCH.
#
# Date: Dec, 2026.

suppressPackageStartupMessages({
  library(data.table)
  library(ggplot2)
  library(jsonlite)
})

args <- commandArgs(trailingOnly = FALSE)
script_path <- sub("^--file=", "", grep("^--file=", args, value = TRUE)[1])
src_dir <- dirname(normalizePath(script_path))
task_dir <- dirname(src_dir)

drop1 <- Sys.getenv("DROP1", "2026-0301")
drop2 <- Sys.getenv("DROP2", "2026-0501")
last_drop <- Sys.getenv("LAST_DROP", "2026-0901")
plot_from <- Sys.getenv("PLOT_FROM", "auto")

scratch <- Sys.getenv("IMM_SCRATCH",
                      file.path("/global/scratch/users", Sys.getenv("USER"), "eoir-panel-data"))
out_dir <- file.path(scratch, basename(task_dir), "output")
sum_dir <- file.path(out_dir, "summaries")
fig_dir <- file.path(out_dir, "figures")
tab_dir <- file.path(out_dir, "tables")
for (d in c(fig_dir, tab_dir)) dir.create(d, recursive = TRUE, showWarnings = FALSE)
in_dir <- file.path(task_dir, "input")

source(file.path(src_dir, "figures_lib.R"))

need <- function(path) {
  if (!file.exists(path)) stop("Missing input ", path, ". Run the earlier tasks (and make summaries) first.")
  path
}

# ---- inputs ------------------------------------------------------------------------------------
monthly <- fread(need(file.path(sum_dir, "masters_monthly.csv")))
docket <- fread(need(file.path(sum_dir, sprintf("docket_size_%s.csv", drop1))))
before_after <- rbindlist(lapply(names(sample_labels), function(s)
  fread(need(file.path(sum_dir, sprintf("docket_before_after_%s.csv", s))))))
covs <- sapply(names(sample_labels), function(s)
  fread(need(file.path(sum_dir, sprintf("covariates_%s.csv", s)))), simplify = FALSE)
courts <- rbindlist(lapply(names(sample_labels), function(s) {
  d <- fread(need(file.path(in_dir, "06_treatment", "court_overlap", s, paste0(drop2, ".csv"))))
  d[, sample := s]
}))
treat_json <- read_json(need(file.path(in_dir, "06_treatment", "build_json", "build_treatment",
                                       paste0(drop2, ".json"))))
by_g <- by_g_table(read_json(need(file.path(in_dir, "07_posttreatment", "build_json",
                                            "join_outcomes", paste0(last_drop, ".json")))))
results <- fread(need(file.path(in_dir, "08_estimation", "results", paste0(last_drop, ".csv"))))
means <- outcome_means(by_g)

# ---- figures --------------------------------------------------------------------------------------
save_fig(fig_masters_over_time(monthly, c(drop1, drop2, last_drop), from = plot_from),
         "fig1_masters_over_time", fig_dir, w = 8, h = 6)
save_fig(fig_docket_size(docket), "fig2_docket_size", fig_dir, w = 8, h = 4.5)
save_fig(fig_docket_before_after(before_after), "fig3_docket_before_after", fig_dir, w = 8, h = 6)
n_courts <- courts[, .N, by = sample][, max(N)]
save_fig(fig_court_overlap(courts), "fig4_court_overlap", fig_dir, w = 9, h = max(5, 0.17 * n_courts + 2))
smd <- rbindlist(lapply(names(covs), function(s) compute_smd(covs[[s]], s)))
save_fig(fig_balance(smd), "fig5_balance", fig_dir, w = 7.5, h = 5)
save_fig(fig_forest(results, means), "fig6_forest", fig_dir, w = 11, h = 6)
save_fig(fig_raw_rates(means, results), "fig7_raw_rates", fig_dir, w = 9, h = 4.5)

# ---- tables ------------------------------------------------------------------------------------------
write_table(table_sample(treat_json, results), "table1_sample", tab_dir,
            caption = "Table 1. Construction of the analysis samples",
            note = "Pairs are proceeding-case pairs. Late switchers are controls that became mega master in a later drop.")
write_table(table_baseline(covs, by_g), "table2_baseline", tab_dir,
            caption = "Table 2. Baseline covariates and outcomes, treated and control",
            note = "SMD is the standardized mean difference (treated minus control). Outcome differences are in percentage points.")
write_table(table_results(results, means), "table3_results", tab_dir,
            caption = "Table 3. Effect of mega masters on drop-4 outcomes (percentage points, standard error in parentheses)",
            note = "M1 raw difference; M2 with court, NAT, CUSTODY and attorney; M3 Abadie IPW-DID (court-clustered bootstrap). Standard errors clustered by court.")
message("Figures in ", fig_dir, "\nTables in ", tab_dir)