# periods.R — 분석 구간(2026-12-05 재설정)과 사건 표. 다른 스크립트에서 source("R/periods.R")로 불러 쓴다.
#   periods : 분석 구간 5개 (data/periods.csv)
#   events  : 그래프 점선용 사건일
#   assign_period(date) : 날짜 → 구간 번호(문자), 구간 밖이면 NA
# 시작일 = 선거일 D-60 (모든 선거에 예외 없이 같은 길이). 60일 = 21대 대선(궐위 선거)이 법적으로 가질 수 있던
#          최대 기간(헌법 68조 2항)이라 다섯 선거가 모두 똑같이 확보하는 가장 긴 창. 21대 대선 D-60 = 2025-04-04 탄핵 인용일
# 종료일 = 선거일 D-1 (공직선거법상 선거운동 마지막 날)
# 민감도 분석: D-30 시작 (periods$sens_start_d30). 2·3·5구간은 생산량 급증 시작 주와 같음
# 버린 규칙과 이유 (2026-12-05 결정, 메시지 분류 결과를 보기 전에 정함)
#   - 생산량 급증 시작 주 ~ D+7 (2026-12-04): 2021년 정당 채널 생산량이 0에 가까워 기준선 0 착시(1구간 11-15),
#     번인 방식에 따라 시작일이 7주 넘게 흔들림, 2025-02~05는 어떤 규칙으로도 계엄 국면과 21대 대선이 안 나뉨,
#     구간 길이가 30~183일로 달라 선거 간 비교가 어려움
#   - D-90: 21대 대선은 D-90 시점에 선거가 확정 전이라 예외가 필요했음
#   - 60일 안에서 급증 주만 남기기: 21대 대선이 9주 중 1주(국민의힘 경선 주)만 남고, 공식 선거운동 시작·사전투표 주가 빠짐

suppressPackageStartupMessages({ library(readr); library(dplyr) })

periods <- read_csv("data/periods.csv", col_types = cols(.default = "c"), progress = FALSE) |>
  mutate(across(c(start, end, sens_start_d30), as.Date),
         label = factor(label, levels = label))

events <- tibble::tribble(
  ~event,       ~date,
  "20대 대선",   "2022-03-09",
  "8회 지선",    "2022-06-01",
  "22대 총선",   "2024-04-10",
  "비상계엄",    "2024-12-03",
  "탄핵 인용",   "2025-04-04",
  "21대 대선",   "2025-06-03",
  "9회 지선",    "2026-06-03"
) |> mutate(date = as.Date(date))

# 대선 구간: 후보 개인 채널 숏츠를 병합하는 구간과 그 구간의 후보
candidate_periods <- c("1", "4")
candidate_actors <- list("1" = c("이재명", "윤석열", "심상정"),
                         "4" = c("이재명", "김문수", "이준석"))

# 분석 표본 여부: 정당 채널 전부 + 대선 구간의 해당 선거 후보 채널
in_sample <- function(actor_type, actor_name, period) {
  !is.na(period) & (actor_type == "party" |
    mapply(function(n, p) !is.na(p) && p %in% candidate_periods && n %in% candidate_actors[[p]],
           actor_name, period))
}

assign_period <- function(d) {
  d <- as.Date(d)
  out <- rep(NA_character_, length(d))
  for (i in seq_len(nrow(periods))) out[d >= periods$start[i] & d <= periods$end[i]] <- periods$period[i]
  out
}
