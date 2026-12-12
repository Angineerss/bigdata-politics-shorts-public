# 02_volume_periods.R
# 정당 채널 주간 생산량으로 구간 경계 후보를 찾는다.
#
# 입력: data/shorts_all.csv (전체 10,702개 목록. 받아쓴 7,940개가 아니라 전체를 씀:
#       받아쓰기 대상은 선거 주변을 우선 뽑아서 생산량 증가가 표집 때문에 생기기 때문)
# 규칙 (미리 정한 기준):
#   - 2021-07-01 이후, 정당 채널(actor_type == "party")만 사용. 후보 채널은 참고 그래프에만 표시
#   - 주 = 월요일 시작 (KST 게시일 기준)
#   - 기준선 = 직전 12주 생산량의 중앙값 (해당 주 제외)
#   - 급증 주 = 생산량 >= 2 × 기준선, 그리고 >= MIN_N 개
#   - 급증 주가 1주 이하 간격으로 이어지면 하나의 '급증 구간'으로 묶음
#   - 5개 정당 합계로 경계 후보를 정하고, 정당별 결과는 보조 근거로 씀
# 출력:
#   output/volume/volume_weekly_by_party.csv   주 × 정당 생산량, 기준선, 급증 여부
#   output/volume/surge_runs.csv               급증 구간 목록 (합계 + 정당별), 가장 가까운 사건
#   output/volume/fig_volume_weekly.png        정당 채널 합계 주간 생산량 + 급증 주 + 사건선
#   output/volume/fig_volume_weekly_by_party.png  정당별 (후보 채널은 주황으로 쌓음)

suppressPackageStartupMessages({
  library(dplyr); library(readr); library(tidyr); library(ggplot2); library(lubridate)
})

START   <- as.Date("2021-07-01")
WINDOW  <- 12   # 기준선 주 수
MULT    <- 2    # 기준선 대비 배수
MIN_N   <- 5    # 합계 기준 최소 개수 (정당별은 3)
MIN_N_P <- 3
GAP     <- 1    # 이 주 수 이하로 끊기면 같은 구간

PARTIES <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")
events <- tibble::tribble(
  ~event,          ~date,
  "20대 대선",      "2022-03-09",
  "8회 지선",       "2022-06-01",
  "22대 총선",      "2024-04-10",
  "비상계엄",       "2024-12-03",
  "탄핵 인용",      "2025-04-04",
  "21대 대선",      "2025-06-03",
  "9회 지선",       "2026-06-03"
) |> mutate(date = as.Date(date))

dir.create("output/volume", recursive = TRUE, showWarnings = FALSE)

raw <- read_csv("data/shorts_all.csv", col_types = cols(.default = "c"), progress = FALSE) |>
  mutate(date = as.Date(date)) |>
  filter(date >= START)

wk <- function(d) floor_date(d, "week", week_start = 1)
weeks <- seq(wk(START), wk(max(raw$date)), by = "week")

weekly <- raw |>
  mutate(week = wk(date)) |>
  count(party, actor_type, week) |>
  complete(party = PARTIES, actor_type = c("party", "candidate"), week = weeks, fill = list(n = 0)) |>
  pivot_wider(names_from = actor_type, values_from = n, names_prefix = "n_")

# 정당이 채널에 첫 숏츠를 올리기 전 주는 기준선 계산에서 뺀다 (창당 전 0 때문에 기준선이 0이 되는 것 방지)
first_week <- weekly |> filter(n_party > 0) |> group_by(party) |> summarise(first = min(week))

flag_surge <- function(df, min_n) {
  df |>
    arrange(week) |>
    mutate(
      baseline = sapply(seq_along(n), function(i) {
        if (i <= WINDOW) return(NA_real_)
        median(n[(i - WINDOW):(i - 1)])
      }),
      surge = !is.na(baseline) & n >= pmax(MULT * baseline, min_n)
    )
}

by_party <- weekly |>
  left_join(first_week, by = "party") |>
  filter(week >= first) |>
  rename(n = n_party) |>
  group_by(party) |>
  group_modify(~ flag_surge(.x, MIN_N_P)) |>
  ungroup()

total <- weekly |>
  group_by(week) |>
  summarise(n = sum(n_party), n_candidate = sum(n_candidate), .groups = "drop") |>
  flag_surge(MIN_N) |>
  mutate(party = "합계")

write_excel_csv(
  bind_rows(total, by_party) |> select(party, week, n_party = n, n_candidate, baseline, surge),
  "output/volume/volume_weekly_by_party.csv"
)

# 급증 주를 구간으로 묶기
runs <- function(df) {
  s <- df |> filter(surge) |> arrange(week)
  if (nrow(s) == 0) return(tibble())
  gap <- c(Inf, as.numeric(diff(s$week)) / 7 - 1)
  s |>
    mutate(run = cumsum(gap > GAP)) |>
    group_by(run) |>
    summarise(start = min(week), end = max(week) + 6,
              weeks = n(), peak_n = max(n), total_n = sum(n), .groups = "drop")
}
nearest_event <- function(s, e) {
  mid <- s + (e - s) / 2
  i <- sapply(mid, function(m) which.min(abs(as.numeric(events$date - m))))
  tibble(event = events$event[i], event_date = events$date[i],
         start_to_event_days = as.numeric(events$date[i] - s))
}

surge_runs <- bind_rows(total, by_party) |>
  group_by(party) |>
  group_modify(~ runs(.x)) |>
  ungroup() |>
  select(-run)
surge_runs <- bind_cols(surge_runs, nearest_event(surge_runs$start, surge_runs$end)) |>
  mutate(party = factor(party, c("합계", PARTIES))) |>
  arrange(party, start)
write_excel_csv(surge_runs, "output/volume/surge_runs.csv")

# 그림 ---------------------------------------------------------------
theme_set(theme_minimal(base_family = "Malgun Gothic", base_size = 11))
ev_layer <- list(
  geom_vline(data = events, aes(xintercept = date), linetype = "dashed", linewidth = 0.4),
  geom_text(data = events, aes(x = date, y = Inf, label = event), angle = 90,
            hjust = 1.1, vjust = -0.4, size = 3, family = "Malgun Gothic")
)

tr <- surge_runs |> filter(party == "합계")
p1 <- ggplot(total, aes(week, n)) +
  geom_rect(data = tr, aes(xmin = start, xmax = end, ymin = -Inf, ymax = Inf),
            inherit.aes = FALSE, fill = "#F4B183", alpha = 0.35) +
  geom_col(fill = "#4472C4", width = 6) +
  geom_line(aes(y = MULT * baseline), colour = "grey30", linewidth = 0.4, na.rm = TRUE) +
  ev_layer +
  scale_x_date(date_breaks = "6 months", date_labels = "%Y-%m") +
  labs(title = "5개 정당 채널 합계 주간 숏츠 생산량",
       subtitle = sprintf("주황 음영 = 급증 구간 (직전 %d주 중앙값의 %d배 이상, 최소 %d개). 회색선 = 급증 기준선. 후보 채널 제외",
                          WINDOW, MULT, MIN_N),
       x = NULL, y = "주간 숏츠 수")
ggsave("output/volume/fig_volume_weekly.png", p1, width = 14, height = 5, dpi = 150, bg = "white")

pr <- surge_runs |> filter(party != "합계") |> mutate(party = factor(party, PARTIES))
long <- weekly |>
  pivot_longer(c(n_party, n_candidate), names_to = "type", values_to = "n") |>
  mutate(type = factor(type, c("n_candidate", "n_party"), c("후보 채널 (참고)", "정당 채널")),
         party = factor(party, PARTIES))
p2 <- ggplot(long, aes(week, n, fill = type)) +
  geom_rect(data = pr, aes(xmin = start, xmax = end, ymin = -Inf, ymax = Inf),
            inherit.aes = FALSE, fill = "#F4B183", alpha = 0.35) +
  geom_col(width = 6) +
  geom_vline(data = events, aes(xintercept = date), linetype = "dashed", linewidth = 0.3) +
  facet_wrap(~ party, ncol = 1, scales = "free_y") +
  scale_fill_manual(values = c("정당 채널" = "#4472C4", "후보 채널 (참고)" = "#F0A030")) +
  scale_x_date(date_breaks = "6 months", date_labels = "%Y-%m") +
  labs(title = "정당별 주간 숏츠 생산량 (주황 음영 = 정당 채널 급증 구간, 점선 = 사건일)",
       x = NULL, y = "주간 숏츠 수", fill = NULL) +
  theme(legend.position = "top")
ggsave("output/volume/fig_volume_weekly_by_party.png", p2, width = 14, height = 13, dpi = 150, bg = "white")

print(as.data.frame(surge_runs), row.names = FALSE)
