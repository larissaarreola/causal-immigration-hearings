# 08_estimation/src/estimation_lib.R
#
# Functions for estimate.R. Needs data.table, fixest, ggplot2, jsonlite loaded
# (estimate.R does that), plus DBI and duckdb for read_table().
#
# Data: output of 07_posttreatment, one row per proceeding-case pair, with
#   G                   treatment (1 = swept into a mega master in the second drop)
#   DeltaY_<outcome>    change in outcome, Y_post - Y_pre (Y_pre = 0), for the outcomes
#                       in_absentia, completed, attorney
#   BASE_CITY_CODE      court (the cluster)
#   NAT, CUSTODY        baseline covariates from the case table
#   has_attorney_d1     baseline covariate: attorney on the first drop's schedule
#   late_switch         1 for controls that became mega master in a later drop
#
# Models, for each outcome, each sample (normal / nonmega) and each variant
# (full / excluding late switchers):
#   M1   DeltaY ~ G, standard errors clustered by court
#   M2   DeltaY ~ G + has_attorney_d1 | court + NAT + CUSTODY fixed effects, clustered by court
#   M3   Abadie (2005) IPW-DID for the ATT, propensity score from a logit on the baseline
#        covariates, court-clustered bootstrap standard errors. Two versions: the
#        unnormalized one (the formula of the theorem) and a normalized (Hajek) one.

samples <- c("normal", "nonmega")
outcomes <- c("in_absentia", "completed", "attorney")
variants <- c("full", "excl_late_switchers")
ps_cap <- 0.99   # propensity scores above this are capped in the weights (reported)


# ---- reading ------------------------------------------------------------------

read_table <- function(path) {
  # Reads the columns the models need. NAT and CUSTODY come from the case table: if 05
  # had to suffix them (the proceeding table has columns with the same name) the _case
  # version is used. Strips embedded null bytes (chr(0)) from string columns so R can
  # read them without throwing string_to_charsexp errors.
  con <- DBI::dbConnect(duckdb::duckdb(shared_home = FALSE))
  on.exit(DBI::dbDisconnect(con, shutdown = TRUE), add = TRUE)
  src <- sprintf("read_parquet('%s')", path)
  cols <- DBI::dbGetQuery(con, sprintf("DESCRIBE SELECT * FROM %s", src))$column_name
  pick <- function(base) if (paste0(base, "_case") %in% cols) paste0(base, "_case") else base
  nat_col <- pick("NAT")
  custody_col <- pick("CUSTODY")
  y_cols <- paste0("DeltaY_", outcomes)
  y_sql <- paste(sprintf("CAST(%s AS DOUBLE) AS %s", y_cols, y_cols), collapse = ", ")
  sql <- sprintf(paste0(
    "SELECT CAST(G AS INTEGER) AS G, ",
    "replace(CAST(BASE_CITY_CODE AS VARCHAR), chr(0), '') AS BASE_CITY_CODE, ",
    'replace(CAST("%s" AS VARCHAR), chr(0), \'\') AS NAT, ',
    'replace(CAST("%s" AS VARCHAR), chr(0), \'\') AS CUSTODY, ',
    "CAST(has_attorney_d1 AS INTEGER) AS has_attorney_d1, ",
    "CAST(late_switch AS INTEGER) AS late_switch, %s FROM %s"),
    nat_col, custody_col, y_sql, src)
  df <- data.table::as.data.table(DBI::dbGetQuery(con, sql))
  list(data = df, covariate_columns = c(NAT = nat_col, CUSTODY = custody_col))
}

prepare_data <- function(df) {
  # Rows that can't be analysed are dropped and counted: no court, no G, or no outcome
  # (the pair has no record in the last drop). Missing NAT / CUSTODY become a level.
  n_start <- nrow(df)
  df <- df[!is.na(BASE_CITY_CODE) & !is.na(G) & !is.na(DeltaY_completed)]
  df[, NAT := ifelse(is.na(NAT), "missing", as.character(NAT))]
  df[, CUSTODY := ifelse(is.na(CUSTODY), "missing", as.character(CUSTODY))]
  df[, BASE_CITY_CODE := as.character(BASE_CITY_CODE)]
  df[, has_attorney_d1 := ifelse(is.na(has_attorney_d1), 0L, has_attorney_d1)]
  list(data = df, rows_read = n_start, rows_dropped = n_start - nrow(df))
}


# ---- models 1 and 2 -------------------------------------------------------------

fit_model1 <- function(df, y) {
  feols(stats::as.formula(paste(y, "~ G")), data = df, vcov = ~BASE_CITY_CODE)
}

fit_model2 <- function(df, y) {
  feols(stats::as.formula(paste(y, "~ G + has_attorney_d1 | BASE_CITY_CODE + NAT + CUSTODY")),
        data = df, vcov = ~BASE_CITY_CODE)
}

extract_g <- function(m) {
  ct <- coeftable(m)
  c(estimate = unname(ct["G", 1]), se = unname(ct["G", 2]))
}


# ---- model 3: Abadie IPW-DID ------------------------------------------------------

fit_pscore <- function(df) {
  # e(X) = Pr(G = 1 | X): logit on the baseline covariates (court, NAT and CUSTODY as
  # fixed effects, attorney as a regressor). NA for rows the fit could not use.
  m <- feglm(G ~ has_attorney_d1 | BASE_CITY_CODE + NAT + CUSTODY, data = df,
             family = "binomial")
  as.numeric(predict(m, newdata = df, type = "response"))
}

ipw_estimators <- function(g, dy, e) {
  # Abadie (2005): tau = E[ dY * (G - e(X)) / (1 - e(X)) ] / P(G = 1)
  # normalized: mean dY of the treated minus the e/(1-e)-weighted mean dY of the controls
  keep <- !is.na(dy) & !is.na(e)
  g <- g[keep]
  dy <- dy[keep]
  e <- pmin(e[keep], ps_cap)
  w <- e / (1 - e)
  c(abadie = mean(dy * (g - e) / (1 - e)) / mean(g),
    normalized = mean(dy[g == 1]) - sum(w[g == 0] * dy[g == 0]) / sum(w[g == 0]))
}

ipw_vector <- function(df, e, y_cols) {
  out <- unlist(lapply(y_cols, function(y) ipw_estimators(df$G, df[[y]], e)))
  # unlist() orders the values abadie, normalized for the first outcome, then the second, ...
  names(out) <- as.vector(outer(c("abadie", "normalized"), y_cols, paste, sep = "__"))
  out
}

bootstrap_ipw <- function(df, y_cols, b, seed) {
  # Court-clustered bootstrap: draw courts with replacement, refit the propensity score
  # and recompute the estimators on each draw.
  set.seed(seed)
  idx <- split(seq_len(nrow(df)), df$BASE_CITY_CODE)
  courts <- names(idx)
  draws <- vector("list", b)
  failed <- 0L
  for (i in seq_len(b)) {
    pick <- sample(courts, length(courts), replace = TRUE)
    d <- df[unlist(idx[pick], use.names = FALSE)]
    r <- tryCatch(ipw_vector(d, fit_pscore(d), y_cols), error = function(err) NULL)
    if (is.null(r)) failed <- failed + 1L else draws[[i]] <- r
  }
  draws <- do.call(rbind, Filter(Negate(is.null), draws))
  list(se = apply(draws, 2, stats::sd, na.rm = TRUE), n_ok = nrow(draws), n_failed = failed)
}

overlap_summary <- function(e, g) {
  one <- function(label, x) {
    x <- x[!is.na(x)]
    data.table(group = label, n = length(x), min = min(x), p01 = unname(quantile(x, 0.01)),
               median = median(x), p99 = unname(quantile(x, 0.99)), max = max(x),
               share_above_cap = mean(x > ps_cap))
  }
  rbind(one("treated", e[g == 1]), one("control", e[g == 0]))
}

plot_overlap <- function(e, g, path, title) {
  d <- data.table(e = e, group = ifelse(g == 1, "G = 1 (mega master)", "G = 0 (control)"))
  p <- ggplot(d[!is.na(e)], aes(x = e, fill = group)) +
    geom_histogram(aes(y = after_stat(density)), bins = 40, alpha = 0.55,
                   position = "identity") +
    labs(x = "estimated propensity score", y = "density", fill = NULL, title = title) +
    theme_minimal()
  ggsave(path, p, width = 7, height = 4, dpi = 150)
}


# ---- one sample, one variant ----------------------------------------------------------

estimate_one <- function(df, sample_name, variant, b, seed, fig_dir) {
  y_cols <- paste0("DeltaY_", outcomes)
  base <- list(sample = sample_name, variant = variant, n = nrow(df),
               n_treated = sum(df$G == 1), n_control = sum(df$G == 0),
               n_courts = length(unique(df$BASE_CITY_CODE)))
  row <- function(outcome, model, est, se) {
    as.data.table(c(base, list(outcome = outcome, model = model, estimate = est, se = se,
                               ci_low = est - 1.96 * se, ci_high = est + 1.96 * se)))
  }
  rows <- list()
  for (o in outcomes) {
    y <- paste0("DeltaY_", o)
    r1 <- extract_g(fit_model1(df, y))
    r2 <- extract_g(fit_model2(df, y))
    rows[[length(rows) + 1L]] <- row(o, "M1 raw DID", r1[["estimate"]], r1[["se"]])
    rows[[length(rows) + 1L]] <- row(o, "M2 conditional DID", r2[["estimate"]], r2[["se"]])
  }

  e <- fit_pscore(df)
  ov <- overlap_summary(e, df$G)
  ov[, `:=`(sample = sample_name, variant = variant)]
  plot_overlap(e, df$G, file.path(fig_dir, sprintf("overlap_%s_%s.png", sample_name, variant)),
               sprintf("Propensity score overlap: %s sample, %s", sample_name, variant))
  point <- ipw_vector(df, e, y_cols)
  bt <- bootstrap_ipw(df, y_cols, b, seed)
  for (o in outcomes) {
    for (v in c("abadie", "normalized")) {
      key <- paste(v, paste0("DeltaY_", o), sep = "__")
      label <- if (v == "abadie") "M3 IPW-DID (Abadie)" else "M3 IPW-DID (normalized)"
      rows[[length(rows) + 1L]] <- row(o, label, point[[key]], bt$se[[key]])
    }
  }
  list(results = rbindlist(rows), overlap = ov,
       bootstrap = data.table(sample = sample_name, variant = variant, b = b,
                              n_ok = bt$n_ok, n_failed = bt$n_failed,
                              n_pscore_na = sum(is.na(e))))
}


# ---- report -----------------------------------------------------------------------------

md_table <- function(res) {
  fmt <- function(est, se) sprintf("%.4f (%.4f)", est, se)
  models <- unique(res$model)
  header <- paste0("| outcome | ", paste(models, collapse = " | "), " |")
  sep <- paste0("|", paste(rep("---", length(models) + 1L), collapse = "|"), "|")
  lines <- vapply(unique(res$outcome), function(o) {
    cells <- vapply(models, function(m) {
      r <- res[outcome == o & model == m]
      fmt(r$estimate, r$se)
    }, character(1))
    paste0("| ", o, " | ", paste(cells, collapse = " | "), " |")
  }, character(1))
  c(header, sep, lines)
}

write_report <- function(path, drop, results, overlap, bootstrap, prep_info) {
  out <- c(sprintf("# Estimation results, last drop %s", drop), "",
           "Estimate (standard error) of the effect of G on DeltaY.", "")
  for (s in samples) {
    for (v in variants) {
      res <- results[sample == s & variant == v]
      out <- c(out, sprintf("## Sample: %s, variant: %s", s, v), "",
               sprintf("n = %d, treated = %d, control = %d, courts = %d", res$n[1],
                       res$n_treated[1], res$n_control[1], res$n_courts[1]), "",
               md_table(res), "")
    }
  }
  writeLines(out, path)
}


# ---- driver ----------------------------------------------------------------------------------

run_estimation <- function(drop, in_dir, out_dir, b = 200L, seed = 20261216L) {
  results_dir <- file.path(out_dir, "results")
  fig_dir <- file.path(out_dir, "figures", drop)
  json_dir <- file.path(out_dir, "build_json", "estimate")
  for (d in c(results_dir, fig_dir, json_dir)) dir.create(d, recursive = TRUE, showWarnings = FALSE)

  results <- list(); overlap <- list(); bootstrap <- list(); prep_info <- list()
  cov_cols <- NULL
  for (s in samples) {
    path <- file.path(in_dir, paste0("tbl_post_", s), paste0(drop, ".parquet"))
    if (!file.exists(path)) stop("Missing input ", path, "; run the 07_posttreatment task first")
    raw <- read_table(path)
    cov_cols <- raw$covariate_columns
    prep <- prepare_data(raw$data)
    prep_info[[s]] <- list(rows_read = prep$rows_read, rows_dropped = prep$rows_dropped,
                           late_switchers = sum(prep$data$late_switch == 1, na.rm = TRUE))
    for (v in variants) {
      df <- if (v == "full") prep$data else prep$data[late_switch == 0]
      message(sprintf("Estimating: sample %s, variant %s (n = %d)", s, v, nrow(df)))
      est <- estimate_one(df, s, v, b, seed + length(results), fig_dir)
      results[[length(results) + 1L]] <- est$results
      overlap[[length(overlap) + 1L]] <- est$overlap
      bootstrap[[length(bootstrap) + 1L]] <- est$bootstrap
    }
  }
  results <- rbindlist(results); overlap <- rbindlist(overlap); bootstrap <- rbindlist(bootstrap)

  fwrite(results, file.path(results_dir, paste0(drop, ".csv")))
  fwrite(overlap, file.path(results_dir, paste0("overlap_", drop, ".csv")))
  write_report(file.path(results_dir, paste0("report_", drop, ".md")), drop, results, overlap,
               bootstrap, prep_info)
  jsonlite::write_json(list(
    run = list(timestamp_utc = format(Sys.time(), tz = "UTC", usetz = TRUE),
               script = "estimate.R", drop = drop),
    parameters = list(bootstrap_draws = b, seed = seed, ps_cap = ps_cap,
                      covariate_columns = as.list(cov_cols)),
    data = prep_info,
    bootstrap = bootstrap,
    overlap = overlap), file.path(json_dir, paste0(drop, ".json")), auto_unbox = TRUE,
    pretty = TRUE, digits = NA)
  invisible(list(results = results, overlap = overlap, bootstrap = bootstrap))
}