# 03_volume_sensitivity.R
# 02_volume_periods.R의 급증 규칙을 기준선 길이(8/12/16주) × 배수(1.5/2/3)로 바꿔 보고
# 사건별 급증 구간이 얼마나 안정적인지 확인한다. (5개 정당 정당 채널 합계 기준)
# 출력: output/volume/sensitivity_runs.csv (조합별 급증 구간 전체)
#       output/volume/sensitivity_by_event.csv (조합 × 사건: 사건일 기준 D-84~D+7 안에 걸친 급증 구간)

suppressPackageStartupMessages({ library(dplyr); library(readr); library(tidyr); library(lubridate) })

START <- as.Date("2021-07-01"); MIN_N <- 5; GAP <- 1
events <- tibble::tribble(
  ~event, ~edate,
  "20대 대선", "2022-03-09", "8회 지선", "2022-06-01", "22대 총선", "2024-04-10",
  "비상계엄", "2024-12-03", "탄핵 인용", "2025-04-04", "21대 대선", "2025-06-03", "9회 지선", "2026-06-03"
) |> mutate(edate = as.Date(edate))

wk <- function(d) floor_date(d, "week", week_start = 1)
raw <- read_csv("data/shorts_all.csv", col_types = cols(.default = "c"), progress = FALSE) |>
  mutate(date = as.Date(date)) |> filter(date >= START, actor_type == "party")
weeks <- seq(wk(START), wk(max(raw$date)), by = "week")
total <- raw |> mutate(week = wk(date)) |> count(week) |>
  complete(week = weeks, fill = list(n = 0)) |> arrange(week)

runs_for <- function(window, mult) {
  n <- total$n
  base <- sapply(seq_along(n), function(i) if (i <= window) NA_real_ else median(n[(i - window):(i - 1)]))
  s <- total |> mutate(surge = !is.na(base) & n >= pmax(mult * base, MIN_N)) |> filter(surge)
  if (!nrow(s)) return(tibble())
  gap <- c(Inf, as.numeric(diff(s$week)) / 7 - 1)
  s |> mutate(run = cumsum(gap > GAP)) |> group_by(run) |>
    summarise(start = min(week), end = max(week) + 6, weeks = n(), total_n = sum(n), .groups = "drop") |>
    select(-run)
}

grid <- expand_grid(window = c(8, 12, 16), mult = c(1.5, 2, 3))
all_runs <- grid |> rowwise() |> mutate(r = list(runs_for(window, mult))) |> unnest(r) |> ungroup()
write_excel_csv(all_runs, "output/volume/sensitivity_runs.csv")

by_event <- grid |> cross_join(events) |>
  left_join(all_runs, by = c("window", "mult"), relationship = "many-to-many") |>
  filter(start <= edate + 7, end >= edate - 84) |>
  group_by(window, mult, event, edate) |>
  summarise(runs = paste0(format(start, "%m-%d"), "~", format(end, "%m-%d"), collapse = ", "),
            first_start = min(start), lead_days = as.numeric(edate[1] - min(start)), .groups = "drop")
by_event <- grid |> cross_join(events) |> left_join(by_event, by = c("window", "mult", "event", "edate")) |>
  mutate(runs = coalesce(runs, "(없음)"))
write_excel_csv(by_event, "output/volume/sensitivity_by_event.csv")

options(width = 200)
print(by_event |> select(event, window, mult, runs, lead_days) |> arrange(match(event, events$event), window, mult) |> as.data.frame(), row.names = FALSE)
cat("\n조합별 급증 구간 수:\n")
print(all_runs |> count(window, mult) |> as.data.frame(), row.names = FALSE)
