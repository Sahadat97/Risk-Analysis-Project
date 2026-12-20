# Module 3, step 6: the same Poisson frequency model in R. Usage: Rscript frequency_glm.R train.csv coefficients.csv
args <- commandArgs(trailingOnly = TRUE)
d <- read.csv(args[1], stringsAsFactors = TRUE)
fit <- glm(claim_count ~ driver_band + vehicle_band + power_band + log_bm + area + log_density,
           family = poisson(link = "log"), offset = log(exposure), data = d)
co <- summary(fit)$coefficients
write.csv(data.frame(term = rownames(co), estimate = co[, 1], std_error = co[, 2]), args[2], row.names = FALSE)
cat(R.version.string, "\n")
