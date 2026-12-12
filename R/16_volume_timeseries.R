# 16_volume_timeseries.R — 생산량 시계열 최종본 (결과물 1). 확정 구간 D-60 ~ D-1 음영
#   실행: 팀프로젝트 폴더에서  Rscript R/16_volume_timeseries.R   (몇 초)
#
# 입력: data/shorts_all.csv (수집 목록 전체. 받아쓰기 여부와 상관없이 '올린 숏츠 수'를 셈)
#       data/analysis_corpus.csv (구간별 분석 대상 수 확인용), R/periods.R
#       공개판처럼 analysis_corpus.csv 가 없으면 이미 만든 output/volume/volume_final_period_n.csv 를 읽어 쓴다
#       (이때 그 파일은 다시 쓰지 않음, 2026-12-12)
# 규칙:
#   - 2021-07-01 이후 (R/01과 같은 제외 기준), 주 = 월요일 시작, KST 게시일
#   - 정당 채널은 전 기간, 후보 채널은 따로 쌓아 표시 (분석 표본에는 대선 구간 해당 후보만 들어감: in_sample())
#   - 음영 = 분석 구간(선거일 D-60 ~ D-1), 점선 = 선거가 아닌 사건(비상계엄·탄핵 인용)
#   - 예전 R/02·03의 '급증 구간' 음영은 쓰지 않음 (구간 근거가 바뀌었기 때문, 2026-12-05)
# 출력 (output/volume/):
#   fig_volume_final.png            5개 정당 합계 주간 생산량 (정당 채널 + 후보 채널)
#   fig_volume_final_by_party.png   정당별 주간 생산량
#   volume_final_weekly.csv         주 × 정당 × 채널 유형 숏츠 수
#   volume_final_period_n.csv       구간별 수집 숏츠 수·분석 표본 수·분석 코퍼스 수

suppressPackageStartupMessages({
  library(dplyr); library(readr); library(tidyr); library(ggplot2); library(lubridate)
})
source("R/periods.R")

START   <- as.Date("2021-07-01")
PARTIES <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")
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
  arrange(party, actor_type, week)
write_excel_csv(weekly, "output/volume/volume_final_weekly.csv")

# 구간별 수: 수집 전체 / 분석 표본(in_sample) / 분석 코퍼스(받아쓰기·OCR 붙은 것) ---------------
raw_p <- raw |> mutate(period = assign_period(date),
                       sample = in_sample(actor_type, actor_name, period))
if (file.exists("data/analysis_corpus.csv")) {
  corpus <- read_csv("data/analysis_corpus.csv", col_types = cols(.default = "c"), progress = FALSE) |>
    mutate(period = assign_period(as.Date(date))) |>
    filter(in_sample(actor_type, actor_name, period))
  period_n <- periods |>
    select(period, label, start, end) |>
    left_join(raw_p |> filter(!is.na(period)) |> count(period, name = "n_collected_all"), by = "period") |>
    left_join(raw_p |> filter(sample) |> count(period, name = "n_sample_collected"), by = "period") |>
    left_join(corpus |> count(period, name = "n_corpus"), by = "period")
  write_excel_csv(period_n, "output/volume/volume_final_period_n.csv")
} else {
  # 공개판: 원문 코퍼스가 없으므로 비공개 저장소에서 만든 구간별 수 표를 그대로 쓴다
  message("data/analysis_corpus.csv 없음 → output/volume/volume_final_period_n.csv 를 읽어 씀 (다시 쓰지 않음)")
  period_n <- read_csv("output/volume/volume_final_period_n.csv", show_col_types = FALSE,
                       col_types = cols(period = "c", start = "D", end = "D"))
}
print(as.data.frame(period_n), row.names = FALSE)

# 그림 -----------------------------------------------------------------------
theme_set(theme_minimal(base_family = "Malgun Gothic", base_size = 11))
fills <- c("정당 채널" = "#4472C4", "후보 채널" = "#F0A030")
shade <- geom_rect(data = periods, aes(xmin = start, xmax = end, ymin = -Inf, ymax = Inf),
                   inherit.aes = FALSE, fill = "grey60", alpha = 0.25)
# 선거일은 음영 오른쪽 끝(D-1) 바로 다음 날이라 점선을 따로 긋지 않고, 선거가 아닌 사건만 표시
ev_other <- events |> filter(event %in% c("비상계엄", "탄핵 인용"))
ev_lines <- geom_vline(data = ev_other, aes(xintercept = date), linetype = "dashed", linewidth = 0.3,
                       colour = "grey35")

total <- weekly |>
  group_by(week, actor_type) |>
  summarise(n = sum(n), .groups = "drop") |>
  mutate(type = factor(actor_type, c("candidate", "party"), c("후보 채널", "정당 채널")))
ymax <- total |> group_by(week) |> summarise(n = sum(n)) |> pull(n) |> max()

lab_periods <- periods |>
  left_join(period_n |> select(period, n_corpus), by = "period") |>
  mutate(mid = start + (end - start) / 2,
         lab = sprintf("%s구간 %s\n(분석 %s개)", period, label, format(n_corpus, big.mark = ",", trim = TRUE)),
         # 1·2구간은 붙어 있어 라벨을 위아래로 엇갈리게 둠
         y = ifelse(period == "2", ymax * 1.06, ymax * 1.20))

p1 <- ggplot(total, aes(week, n, fill = type)) +
  shade +
  geom_col(width = 6) +
  ev_lines +
  geom_text(data = ev_other, aes(x = date, y = ymax * 1.02, label = event), inherit.aes = FALSE,
            angle = 90, hjust = 1, vjust = -0.4, size = 2.8, colour = "grey30", family = "Malgun Gothic") +
  geom_label(data = lab_periods, aes(x = mid, y = y, label = lab), inherit.aes = FALSE,
             size = 2.8, family = "Malgun Gothic", linewidth = 0, fill = "white", lineheight = 0.9) +
  scale_fill_manual(values = fills, breaks = c("정당 채널", "후보 채널")) +
  scale_x_date(date_breaks = "6 months", date_labels = "%Y-%m", expand = expansion(mult = 0.01)) +
  scale_y_continuous(expand = expansion(mult = c(0, 0.02))) +
  coord_cartesian(ylim = c(0, ymax * 1.26), clip = "off") +
  labs(title = sprintf("5개 정당 유튜브 숏츠 주간 생산량 (2021-07 ~ %s)", format(max(raw$date), "%Y-%m")),
       subtitle = paste0("회색 음영 = 분석 구간(선거일 D-60 ~ D-1, 음영 끝 다음 날이 선거일), 점선 = 비상계엄·탄핵 인용. ",
                         "후보 채널은 대선 구간의 해당 후보만 분석에 포함"),
       x = NULL, y = "주간 숏츠 수", fill = NULL,
       caption = sprintf("자료: YouTube Data API 수집 목록 %s개 중 2021-07-01 이후. 주 = 월요일 시작(KST)",
                         format(nrow(raw), big.mark = ","))) +
  theme(legend.position = "top", panel.grid.minor = element_blank(), plot.margin = margin(6, 30, 6, 6))
ggsave("output/volume/fig_volume_final.png", p1, width = 14, height = 6, dpi = 200, bg = "white")

long <- weekly |>
  mutate(type = factor(actor_type, c("candidate", "party"), c("후보 채널", "정당 채널")),
         party = factor(party, PARTIES))
p2 <- ggplot(long, aes(week, n, fill = type)) +
  shade +
  geom_col(width = 6) +
  ev_lines +
  facet_wrap(~ party, ncol = 1, scales = "free_y") +
  scale_fill_manual(values = fills, breaks = c("정당 채널", "후보 채널")) +
  scale_x_date(date_breaks = "6 months", date_labels = "%Y-%m", expand = expansion(mult = 0.01)) +
  labs(title = "정당별 숏츠 주간 생산량",
       subtitle = "회색 음영 = 분석 구간(선거일 D-60 ~ D-1), 점선 = 비상계엄(2024-12-03)·탄핵 인용(2025-04-04). 세로축 범위는 정당마다 다름",
       x = NULL, y = "주간 숏츠 수", fill = NULL) +
  theme(legend.position = "top", panel.grid.minor = element_blank(), plot.margin = margin(6, 30, 6, 6),
        strip.text = element_text(face = "bold", hjust = 0))
ggsave("output/volume/fig_volume_final_by_party.png", p2, width = 14, height = 12, dpi = 200, bg = "white")
cat("저장: output/volume/fig_volume_final.png, fig_volume_final_by_party.png\n")
