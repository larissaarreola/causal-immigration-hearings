# 09_figures/src/figures_lib.R
#
# Figure and table functions for figures.R (data.table, ggplot2 and jsonlite are loaded there).
# Each figure function takes small data frames (the summaries written by summarize.py, or
# the csv / json files other tasks already write) and returns a ggplot. Each table function
# returns a data.table of strings, written by write_table() as csv, markdown and LaTeX.
#
# Figures
#   1 masters over time     all master hearings vs mega masters, by month
#   2 docket size           size of the master hearing groups scheduled after drop 1
#   3 docket before/after   docket size of the analysed pairs at drop 1 and drop 2, by G
#   4 court overlap         share of treated pairs per court (which courts are kept)
#   5 balance               standardized mean differences before any adjustment
#   6 forest                estimates and 95% CIs of all models
#   7 raw rates             raw outcome rates, treated vs control
# Tables
#   1 sample construction   2 baseline covariates and outcomes by G   3 main results

normal_threshold <- 25
mega_threshold <- 50

col_control <- "#6E7E85"
col_treated <- "#232E33"
col_grey    <- "#BBBAC6"

sample_labels <- c(normal = "Normal sample (docket of at most 25 at drop 1)",
                   nonmega = "Non-mega sample (docket under 50 at drop 1)")
outcome_labels <- c(in_absentia = "In absentia order", completed = "Case completed",
                    attorney = "Attorney on schedule")
model_labels <- c("M1 raw DID" = "M1: raw difference",
                  "M2 conditional DID" = "M2: + court, NAT, CUSTODY, attorney",
                  "M3 IPW-DID (Abadie)" = "M3: IPW-DID")
variant_labels <- c(full = "All controls (ITT)", excl_late_switchers = "Excluding late switchers")

theme_paper <- function() {
  theme_minimal(base_size = 11) +
    theme(panel.grid.minor = element_blank(),
          plot.title = element_text(face = "bold", size = 12),
          plot.title.position = "plot",
          strip.text = element_text(face = "bold"),
          legend.position = "bottom")
}

g_factor <- function(g) {
  factor(ifelse(g == 1, "Treated (G = 1)", "Control (G = 0)"),
         levels = c("Control (G = 0)", "Treated (G = 1)"))
}

save_fig <- function(p, name, fig_dir, w = 7, h = 4.5) {
  ggsave(file.path(fig_dir, paste0(name, ".pdf")), p, width = w, height = h)
  ggsave(file.path(fig_dir, paste0(name, ".png")), p, width = w, height = h, dpi = 300)
  invisible(p)
}

drop_date <- function(drop) as.Date(sprintf("%s-%s-%s", substr(drop, 1, 4), substr(drop, 6, 7), substr(drop, 8, 9)))


# ---- reading small inputs ---------------------------------------------------------------

read_json <- function(path) jsonlite::fromJSON(path, simplifyVector = FALSE)

# 07's join_outcomes json: the outcome means and counts by G, one row per sample and G
by_g_table <- function(j) {
  rbindlist(lapply(names(j$samples), function(s) {
    out <- rbindlist(lapply(j$samples[[s]]$by_G, as.data.table), fill = TRUE)
    out[, sample := s]
    out
  }), fill = TRUE)
}

outcome_means <- function(by_g) {
  long <- melt(by_g, id.vars = c("sample", "G"), measure.vars = patterns("^mean_Y_"),
               variable.name = "outcome", value.name = "mean")
  long[, outcome := sub("^mean_Y_", "", outcome)]
  long
}


# ---- figure 1: all master hearings vs mega masters, by month ----------------------------------

fig_masters_over_time <- function(monthly, drops, from = "auto", to = "2029-12-31") {
  m <- copy(monthly)
  m[, month := as.Date(month)]
  first_mega <- min(m[n_mega_groups > 0, month])
  start <- if (identical(from, "auto")) seq(first_mega, by = "-12 months", length.out = 2)[2] else as.Date(from)
  end <- if (is.null(to)) max(m$month, na.rm = TRUE) else as.Date(to)
  m <- m[month >= start & month <= end]
  panel_a <- "Master hearings per month (city, judge, shift, day)"
  panel_b <- "Share of respondents scheduled in mega masters"
  counts <- rbind(
    m[, .(month, kind = "Other master hearings", value = n_groups - n_mega_groups, panel = panel_a)],
    m[, .(month, kind = "Mega masters (50 or more primary respondents)", value = n_mega_groups, panel = panel_a)])
  counts[, kind := factor(kind, levels = c("Other master hearings", "Mega masters (50 or more primary respondents)"))]
  share <- m[, .(month, value = 100 * primary_mega / primary_all, panel = panel_b)]
  dd <- data.table(date = drop_date(drops), label = c("drop 1", "drop 2", "drop 4")[seq_along(drops)],
                   panel = factor(panel_a, levels = c(panel_a, panel_b)))
  counts[, panel := factor(panel, levels = c(panel_a, panel_b))]
  share[, panel := factor(panel, levels = c(panel_a, panel_b))]
  ggplot() +
    geom_col(data = counts, aes(month, value, fill = kind), width = 25) +
    geom_line(data = share, aes(month, value), color = col_treated, linewidth = 0.8) +
    geom_vline(data = dd, aes(xintercept = date), linetype = "dotted", color = "grey30") +
    geom_text(data = dd, aes(date, Inf, label = label), vjust = 1.5, hjust = 1.1, size = 3, color = "grey30") +
    facet_wrap(~panel, ncol = 1, scales = "free_y") +
    scale_fill_manual(values = c(col_grey, col_treated), name = NULL) +
    scale_x_date(date_breaks = "3 months", date_labels = "%b %Y") +
    labs(x = NULL, y = NULL,
         title = "Mega masters are a small share of master hearings but a large share of respondents",
         subtitle = "Top: hearing groups per month. Bottom: percent of primary respondents in master hearings who sit in a mega master.") +
    theme_paper() + theme(axis.text.x = element_text(angle = 45, hjust = 1))
}


# ---- figure 2: docket size at drop 1 ---------------------------------------------------------------

fig_docket_size <- function(sz) {
  d <- copy(sz)
  d[, category := factor(fifelse(bin_start <= normal_threshold, "Normal docket (up to 25)",
                         fifelse(bin_start < mega_threshold, "In between (26 to 49)",
                                 "Mega master (50 or more)")),
                         levels = c("Normal docket (up to 25)", "In between (26 to 49)", "Mega master (50 or more)"))]
  share_mega <- 100 * d[bin_start >= mega_threshold, sum(n_groups)] / d[, sum(n_groups)]
  ggplot(d, aes(bin_start, n_groups, fill = category)) +
    geom_col(width = 4.5) +
    scale_y_log10(labels = scales_comma) +
    scale_x_continuous(breaks = c(0, 25, 50, 100, 150, 200), labels = c("0", "25", "50", "100", "150", "200+")) +
    scale_fill_manual(values = c(col_control, col_grey, col_treated), name = NULL) +
    labs(x = "Primary respondents scheduled in the hearing group", y = "Hearing groups (log scale)",
         title = "How big are master hearings?",
         subtitle = sprintf("Master hearing groups scheduled after drop 1, as recorded in drop 1. %.1f%% have 50 or more primary respondents.", share_mega)) +
    theme_paper()
}

scales_comma <- function(x) format(x, big.mark = ",", scientific = FALSE, trim = TRUE)


# ---- figure 3: docket size before and after, by G ------------------------------------------------------

fig_docket_before_after <- function(ba) {
  d <- copy(ba)
  d[, share := 100 * n / sum(n), by = .(sample, G, period)]
  d[, G := g_factor(G)]
  d[, sample := factor(sample, levels = names(sample_labels), labels = sample_labels)]
  ggplot(d, aes(bin_start, share, fill = period)) +
    geom_col(position = "identity", alpha = 0.6, width = 4.5) +
    geom_vline(xintercept = c(normal_threshold + 0.5, mega_threshold - 0.5), linetype = "dotted") +
    facet_grid(sample ~ G, scales = "free_y", labeller = labeller(sample = label_wrap_gen(28))) +
    scale_fill_manual(values = c("drop 1" = "#B7CECE", "drop 2" = "#232E33"), name = NULL) +
    scale_x_continuous(breaks = c(0, 25, 50, 100, 150), labels = c("0", "25", "50", "100", "150+")) +
    labs(x = "Primary respondents in the pair's hearing group", y = "Percent of pairs",
         title = "Docket size of treated and control pairs at drops 1 and 2",
         subtitle = "Dotted lines at 25 and 50 primary respondents. Hearing group of each pair as recorded in drops 1 and 2.") +
    theme_paper()
}


# ---- figure 4: court overlap ----------------------------------------------------------------------------

fig_court_overlap <- function(courts) {
  d <- copy(courts)
  d[, share := 100 * n_g1 / n_pairs]
  d[, kept := factor(ifelse(kept, "Kept (at least one G = 1 pair)", "Dropped (no G = 1 pair)"),
                     levels = c("Kept (at least one G = 1 pair)", "Dropped (no G = 1 pair)"))]
  d[, key := paste(sample, BASE_CITY_CODE, sep = "___")]
  d[, key := factor(key, levels = d[order(share, n_pairs), key])]
  d[, sample := factor(sample, levels = names(sample_labels), labels = sample_labels)]
  ggplot(d, aes(share, key, color = kept)) +
    geom_segment(aes(x = 0, xend = share, yend = key), linewidth = 0.4) +
    geom_point(aes(size = n_pairs)) +
    facet_wrap(~sample, scales = "free_y", ncol = 2, labeller = labeller(sample = label_wrap_gen(30))) +
    scale_y_discrete(labels = function(x) sub("^.*___", "", x)) +
    scale_color_manual(values = c(col_treated, col_grey), name = NULL) +
    scale_size(range = c(1, 4.5), name = "Pairs in court", labels = scales_comma) +
    labs(x = "Percent of pairs treated (G = 1)", y = NULL,
         title = "Courts that used mega masters",
         subtitle = "Courts without any treated pair are dropped, since they have no comparison.") +
    theme_paper() + theme(axis.text.y = element_text(size = 7))
}


# ---- figure 5: balance before adjustment -------------------------------------------------------------------

compute_smd <- function(cov, sample_name) {
  cat_rows <- cov[type == "cat"]
  cat_rows[, p := n / sum(n), by = .(variable, G)]
  wide <- dcast(cat_rows, variable + level ~ G, value.var = "p", fill = 0)
  setnames(wide, c("0", "1"), c("p0", "p1"))
  wide <- wide[!(variable == "has_attorney_d1" & level == "0")]
  wide[, smd := (p1 - p0) / sqrt((p1 * (1 - p1) + p0 * (1 - p0)) / 2)]
  wide[, label := fifelse(variable == "has_attorney_d1", "Attorney at drop 1",
                          paste0(variable, ": ", level))]
  num <- cov[type == "num"]
  numw <- dcast(num, variable ~ G, value.var = c("mean", "sd"))
  numw[, smd := (mean_1 - mean_0) / sqrt((sd_1^2 + sd_0^2) / 2)]
  numw[, label := "Docket size at drop 1"]
  out <- rbind(wide[, .(label, smd)], numw[, .(label, smd)])
  out[, sample := sample_name]
  out
}

fig_balance <- function(smd) {
  d <- copy(smd)
  d[, label := factor(label, levels = d[, .(m = mean(abs(smd))), by = label][order(m), label])]
  d[, sample := factor(sample, levels = names(sample_labels), labels = sample_labels)]
  ggplot(d, aes(smd, label, color = sample, shape = sample)) +
    geom_vline(xintercept = 0) +
    geom_vline(xintercept = c(-0.1, 0.1), linetype = "dashed", color = "grey50") +
    geom_point(size = 2.2, position = position_dodge(width = 0.5)) +
    scale_color_manual(values = c("#6E7E85", "#232E33"), name = NULL) +
    scale_shape_manual(values = c(16, 17), name = NULL) +
    guides(color = guide_legend(nrow = 2), shape = guide_legend(nrow = 2)) +
    labs(x = "Standardized mean difference (treated minus control), before any adjustment", y = NULL,
         title = "Treated and control pairs differ at baseline",
         subtitle = "Dashed lines at 0.1. This is why M2 and M3 adjust for these covariates.") +
    theme_paper()
}


# ---- figure 6: all estimates ----------------------------------------------------------------------------------

fig_forest <- function(results, means) {
  d <- results[model != "M3 IPW-DID (normalized)"]
  d[, model := factor(model, levels = rev(names(model_labels)), labels = rev(model_labels))]
  d[, variant := factor(variant, levels = names(variant_labels), labels = variant_labels)]
  d[, outcome_f := factor(outcome, levels = names(outcome_labels), labels = outcome_labels)]
  d[, sample_f := factor(sample, levels = names(sample_labels), labels = sample_labels)]
  ctrl <- means[G == 0]
  ctrl[, `:=`(outcome_f = factor(outcome, levels = names(outcome_labels), labels = outcome_labels),
              sample_f = factor(sample, levels = names(sample_labels), labels = c("Normal sample", "Non-mega sample")),
              label = sprintf("control mean %.1f%%", 100 * mean))]
  ggplot(d, aes(100 * estimate, model, color = variant, shape = variant)) +
    geom_vline(xintercept = 0, linetype = "dashed") +
    geom_pointrange(aes(xmin = 100 * ci_low, xmax = 100 * ci_high), position = position_dodge(width = 0.6),
                    size = 0.35, linewidth = 0.5) +
    geom_text(data = ctrl, aes(x = Inf, y = Inf, label = label), inherit.aes = FALSE,
              hjust = 1.05, vjust = 1.5, size = 3, color = "grey30") +
    facet_grid(sample_f ~ outcome_f, scales = "free_x", labeller = labeller(sample_f = label_wrap_gen(16))) +
    scale_color_manual(values = c(col_treated, col_control), name = NULL) +
    scale_shape_manual(values = c(16, 15), name = NULL) +
    labs(x = "Effect of being swept into a mega master (percentage points, 95% CI)", y = NULL,
         title = "Effect of mega masters on outcomes at drop 4",
         subtitle = "Standard errors clustered by court (M1, M2) or court-clustered bootstrap (M3).") +
    theme_paper() + theme(axis.text.y = element_text(size = 8))
}


# ---- figure 7: raw outcome rates ---------------------------------------------------------------------------------

fig_raw_rates <- function(means, results) {
  n_g <- unique(results[variant == "full", .(sample, n_treated, n_control)])
  n_g <- rbind(n_g[, .(sample, G = 1L, n = n_treated)], n_g[, .(sample, G = 0L, n = n_control)])
  d <- merge(means, n_g, by = c("sample", "G"))
  d[, `:=`(se = sqrt(mean * (1 - mean) / n))]
  d[, `:=`(group = g_factor(G),
           outcome_f = factor(outcome, levels = names(outcome_labels), labels = outcome_labels),
           sample_f = factor(sample, levels = names(sample_labels),
                             labels = c("Normal sample", "Non-mega sample")))]
  ggplot(d, aes(sample_f, 100 * mean, fill = group)) +
    geom_col(position = position_dodge(width = 0.8), width = 0.7) +
    geom_errorbar(aes(ymin = 100 * (mean - 1.96 * se), ymax = 100 * (mean + 1.96 * se)),
                  position = position_dodge(width = 0.8), width = 0.2) +
    geom_text(aes(label = sprintf("%.1f", 100 * mean), y = 100 * (mean + 1.96 * se)),
              position = position_dodge(width = 0.8), vjust = -0.5, size = 3) +
    facet_wrap(~outcome_f) +
    scale_fill_manual(values = c(col_control, col_treated), name = NULL) +
    scale_y_continuous(expand = expansion(mult = c(0, 0.12))) +
    labs(x = NULL, y = "Percent of pairs at drop 4",
         title = "Raw outcome rates",
         subtitle = "Before any adjustment. Error bars show 95% intervals (simple binomial).") +
    theme_paper()
}


# ---- tables ---------------------------------------------------------------------------------------------------------------

fmt_n <- function(x) format(round(x), big.mark = ",", trim = TRUE)
fmt_pct <- function(x, digits = 1) sprintf(paste0("%.", digits, "f"), 100 * x)

write_table <- function(df, stem, dir, caption = NULL, note = NULL) {
  df <- as.data.table(df)
  fwrite(df, file.path(dir, paste0(stem, ".csv")))

  md <- c(if (!is.null(caption)) c(paste0("**", caption, "**"), ""),
          paste0("| ", paste(names(df), collapse = " | "), " |"),
          paste0("|", paste(rep("---", ncol(df)), collapse = "|"), "|"),
          apply(df, 1, function(r) paste0("| ", paste(r, collapse = " | "), " |")),
          if (!is.null(note)) c("", note))
  writeLines(md, file.path(dir, paste0(stem, ".md")))

  esc <- function(x) gsub("([%&#_$])", "\\\\\\1", x)
  body <- apply(df, 1, function(r) {
    if (all(r[-1] == "")) paste0("\\midrule \\textit{", esc(r[1]), "} & ",
                                 paste(rep("", ncol(df) - 1), collapse = " & "), " \\\\")
    else paste0(paste(esc(r), collapse = " & "), " \\\\")
  })
  tex <- c(paste0("\\begin{tabular}{l", paste(rep("r", ncol(df) - 1), collapse = ""), "}"),
           "\\toprule",
           paste0(paste(esc(names(df)), collapse = " & "), " \\\\"),
           "\\midrule", body, "\\bottomrule", "\\end{tabular}")
  writeLines(tex, file.path(dir, paste0(stem, ".tex")))
}

# table 1: how the final samples are built
table_sample <- function(treat_json, results) {
  step <- function(s, i) treat_json$samples[[s]]$funnel[[i]]$n_rows
  full <- results[variant == "full", .SD[1], by = sample]
  excl <- results[variant == "excl_late_switchers", .SD[1], by = sample]
  get <- function(f) vapply(c("normal", "nonmega"), f, numeric(1))
  rows <- list(
    c("Pretreatment pairs (drop 1 selection)", get(function(s) step(s, 1))),
    c("Still have a hearing in drop 2", get(function(s) step(s, 2))),
    c("Treatment G is defined", get(function(s) step(s, 3))),
    c("In courts with at least one treated pair", get(function(s) step(s, 4))),
    c("With an outcome in drop 4 (analysis sample)", get(function(s) full[sample == s, n])),
    c("   Treated (G = 1)", get(function(s) full[sample == s, n_treated])),
    c("   Control (G = 0)", get(function(s) full[sample == s, n_control])),
    c("   of which late switchers", get(function(s) full[sample == s, n] - excl[sample == s, n])),
    c("Courts in the analysis", get(function(s) full[sample == s, n_courts])))
  out <- as.data.table(do.call(rbind, lapply(rows, function(r) c(r[1], fmt_n(as.numeric(r[-1]))))))
  setnames(out, c("Step", "Normal sample", "Non-mega sample"))
  out
}

# table 2: baseline covariates and outcomes by G
table_baseline <- function(covs, by_g) {
  one <- function(s) {
    cov <- covs[[s]]
    cat_rows <- cov[type == "cat"]
    cat_rows[, p := n / sum(n), by = .(variable, G)]
    num <- cov[type == "num"]
    smd <- compute_smd(cov, s)
    cell <- function(label, p1, p0, smd_val) c(label, p1, p0, smd_val)
    rows <- list(c("N (pairs)", fmt_n(sum(cat_rows[variable == "has_attorney_d1" & G == 1, n])),
                   fmt_n(sum(cat_rows[variable == "has_attorney_d1" & G == 0, n])), ""))
    for (v in unique(cat_rows$variable)) {
      lv <- if (v == "has_attorney_d1") "1" else cat_rows[variable == v][order(-n), unique(level)]
      for (l in lv) {
        p1 <- cat_rows[variable == v & level == l & G == 1, p]
        p0 <- cat_rows[variable == v & level == l & G == 0, p]
        lab <- if (v == "has_attorney_d1") "Attorney at drop 1 (%)" else paste0(v, " = ", l, " (%)")
        key <- if (v == "has_attorney_d1") "Attorney at drop 1" else paste0(v, ": ", l)
        s_val <- smd[label == key, smd]
        rows[[length(rows) + 1L]] <- c(lab, fmt_pct(ifelse(length(p1), p1, 0)),
                                       fmt_pct(ifelse(length(p0), p0, 0)),
                              sprintf("%.2f", ifelse(length(s_val), s_val, NA)))
      }
    }
    rows[[length(rows) + 1L]] <- c("Docket size at drop 1, mean (sd)",
                                   sprintf("%.1f (%.1f)", num[G == 1, mean], num[G == 1, sd]),
                                   sprintf("%.1f (%.1f)", num[G == 0, mean], num[G == 0, sd]),
                                   sprintf("%.2f", smd[label == "Docket size at drop 1", smd]))
    do.call(rbind, rows)
  }
  panel_a <- lapply(c("normal", "nonmega"), function(s) {
    dt <- as.data.table(one(s))
    setnames(dt, c("label", "treated", "control", "smd"))
    dt[, order := .I]
    dt
  })
  a_dt <- merge(panel_a[[1]], panel_a[[2]], by = "label", all = TRUE, suffixes = c("_1", "_2"))
  setorder(a_dt, order_1, order_2, na.last = TRUE)
  a_dt[, c("order_1", "order_2") := NULL]
  a_dt[is.na(a_dt)] <- ""
  a <- as.matrix(a_dt)
  # panel B: outcome means by G (percent), difference in the last column
  means <- outcome_means(by_g)
  b <- do.call(rbind, lapply(names(outcome_labels), function(o) {
    cells <- unlist(lapply(c("normal", "nonmega"), function(s) {
      m1 <- means[sample == s & outcome == o & G == 1, mean]
      m0 <- means[sample == s & outcome == o & G == 0, mean]
      c(fmt_pct(m1), fmt_pct(m0), sprintf("%+.1f", 100 * (m1 - m0)))
    }))
    c(paste0(outcome_labels[[o]], " at drop 4 (%)"), cells)
  }))
  hdr <- function(txt) c(txt, rep("", 6))
  out <- as.data.table(rbind(hdr("Baseline covariates (drop 1)"), a,
                             hdr("Outcomes at drop 4 (difference in the third column of each sample, in points)"), b))
  setnames(out, c("", "Normal: treated", "Normal: control", "Normal: SMD",
                  "Non-mega: treated", "Non-mega: control", "Non-mega: SMD"))
  out
}

# table 3: main results, percentage points
table_results <- function(results, means) {
  d <- copy(results)
  d[, cell := sprintf("%.2f (%.2f)", 100 * estimate, 100 * se)]
  wide <- dcast(d, sample + variant + outcome ~ model, value.var = "cell")
  ctrl <- means[G == 0, .(sample, outcome, control_mean = fmt_pct(mean))]
  wide <- merge(wide, ctrl, by = c("sample", "outcome"))
  wide[, `:=`(sample = factor(sample, levels = names(sample_labels)),
              variant = factor(variant, levels = names(variant_labels)),
              outcome = factor(outcome, levels = names(outcome_labels)))]
  setorder(wide, sample, variant, outcome)
  out <- wide[, .(Sample = c("Normal", "Non-mega")[as.integer(sample)],
                  Controls = c("All", "Excl. late switchers")[as.integer(variant)],
                  Outcome = outcome_labels[as.character(outcome)],
                  `Control mean (%)` = control_mean,
                  `M1 raw` = `M1 raw DID`, `M2 conditional` = `M2 conditional DID`,
                  `M3 IPW (Abadie)` = `M3 IPW-DID (Abadie)`,
                  `M3 IPW (normalized)` = `M3 IPW-DID (normalized)`)]
  out
}