# 12_coding_sample.R — 메시지 분류 평가 표본 275개 추출 (방법론_LLM_메시지분류.md 4.2절)
# 입력 : data/analysis_corpus.csv, R/periods.R
# 출력 : data/coding_sample_276.csv   (표본 275 = 시험 59 + 본 평가 216. eval 열: 실제 사용 = 시험 1회차 30 + 테스트 80, 4절)
#        data/coding_sample_reserve.csv (칸별 예비 영상, 순번대로)
# 실행 : Rscript R/12_coding_sample.R   (유료 API 호출 없음)
#
# 설계 (2026-12-05 팀 합의)
#   - 모집단 = in_sample() 5개 구간 선거 구간 영상 3,520개 (2구간 포함)
#   - 구간별로 따로 추출한다. 구간 안에서 정당별 칸마다 무작위 순서를 매기고
#     1~3번 = 시험(pilot), 4~14번 = 본 평가(main), 15번 이후 = 예비(reserve)
#   - 칸 영상이 14개 미만이면 전부 넣는다 (2구간 국민의힘 10개: 1~2번 시험, 3~10번 본 평가.
#     그중 1개가 개발용 영상이라 예비 없이 빠져 9개 = 시험 2 + 본 7)
#   - seed = 2026 * 100 + 구간 번호. 구간마다 seed를 따로 두어 한 구간을 다시 뽑아도 다른 구간이 바뀌지 않게 함
#   - 칸 가중치 w = 칸 모집단 N / 칸 본 평가 수 n (가중 성능 추정용)
#
# 교체 규칙 (결과를 보기 전에 정함)
#   표본 영상이 아원의 개발용 영상(30+30, 코드북·프롬프트 예시)과 겹치면 그 영상을 빼고
#   같은 칸 예비 영상 중 순번이 가장 앞선 것으로 바꾼다. 바꾼 영상은 빠진 영상의 set(pilot/main)을 이어받는다.
#   개발용 ID 목록은 data/dev_ids.csv에 두고 다시 실행한다.

source("R/periods.R")


N_PILOT <- 3
N_MAIN  <- 11

corpus <- read_csv("data/analysis_corpus.csv", col_types = cols(.default = "c"), progress = FALSE) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period))
stopifnot(nrow(corpus) == 3520)

# 아원 개발용 영상 ID: data/dev_ids.csv (열 이름 id, 한 줄에 하나). 파일이 없으면 교체 없이 추출
dev_ids <- if (file.exists("data/dev_ids.csv")) {
  trimws(read_csv("data/dev_ids.csv", col_types = cols(.default = "c"), progress = FALSE)$id)
} else character(0)
cat("개발용 영상", length(dev_ids), "개, 그중 선거 구간 안", sum(dev_ids %in% corpus$id), "개
")

# 1) 순번은 개발용 영상을 포함한 칸 전체에 매긴다. 개발용 목록이 생겨도 다른 영상의 순번은 바뀌지 않는다
draw_period <- function(p) {
  set.seed(2026 * 100 + as.integer(p))
  corpus |>
    filter(period == p) |>
    arrange(party, id) |>                       # 입력 순서에 따라 결과가 바뀌지 않게 고정
    group_by(party) |>
    mutate(cell_N = n(),
           cell_rank = sample.int(n())) |>
    ungroup()
}

ranked <- bind_rows(lapply(periods$period, draw_period)) |>
  group_by(period, party) |>
  mutate(n_pilot = ifelse(cell_N < N_PILOT + N_MAIN, round(cell_N * N_PILOT / (N_PILOT + N_MAIN)), N_PILOT),
         n_take  = pmin(cell_N, N_PILOT + N_MAIN),
         set = case_when(cell_rank <= n_pilot ~ "pilot",
                         cell_rank <= n_take  ~ "main",
                         TRUE                 ~ "reserve")) |>
  ungroup()

# 2) 교체: 표본에 든 개발용 영상을 빼고, 같은 칸 예비 영상(개발용 제외) 중 순번이 앞선 것에 빠진 영상의 set을 넘긴다
replace_dev <- function(d) {
  out <- d$set[d$set != "reserve" & d$id %in% dev_ids]
  out <- out[order(out != "pilot")]             # 시험 자리부터 채움
  d$set[d$id %in% dev_ids] <- "dev_excluded"
  cand <- which(d$set == "reserve")
  cand <- cand[order(d$cell_rank[cand])]
  k <- min(length(out), length(cand))
  if (length(out) > k) warning(d$period[1], "구간 ", d$party[1], ": 예비 영상이 모자라 ", length(out) - k, "개 못 채움")
  if (k > 0) d$set[cand[seq_len(k)]] <- out[seq_len(k)]
  d
}
ranked <- bind_rows(lapply(split(ranked, list(ranked$period, ranked$party), drop = TRUE), replace_dev))
cat("교체한 영상", sum(ranked$set == "dev_excluded" & ranked$cell_rank <= ranked$n_take), "개
")

cols <- c("id", "period", "party", "actor_name", "actor_type", "date", "cell_N", "cell_rank", "set")

sample_276 <- ranked |>
  filter(set %in% c("pilot", "main")) |>
  group_by(period, party) |>
  mutate(n_main = sum(set == "main"),
         weight = ifelse(set == "main", cell_N / n_main, NA_real_)) |>
  ungroup() |>
  arrange(period, party, cell_rank) |>
  select(all_of(cols), weight)

# 3) 시험 코딩 회차 (2026-12-05 추가): 구간마다 시험 영상의 절반(round)을 1회차로, 나머지를 2회차로.
#    두 코더가 1회차에 같은 영상을 코딩하고 토론·코드북 수정 뒤 2회차를 한다. seed = 2026 * 10 + 구간
assign_round <- function(d) {
  set.seed(2026 * 10 + as.integer(d$period[1]))
  k <- round(nrow(d) / 2)
  d$round <- ifelse(sample.int(nrow(d)) <= k, 1L, 2L)
  d
}
pilot_round <- sample_276 |> filter(set == "pilot") |> arrange(period, id) |>
  (\(x) bind_rows(lapply(split(x, x$period), assign_round)))() |> select(id, round)
sample_276 <- sample_276 |> left_join(pilot_round, by = "id")

# 4) 평가 표본 축소 (2026-12-05 팀 결정, 시험 1회차 불일치·본 평가 결과를 보기 전)
#    시험은 1회차 30개로만 끝내고, 테스트 표본은 칸당 N_TEST개 = 80개.
#    칸마다 시험 2회차 영상(아무도 보지 않은 무작위 영상)을 먼저 넣고, 모자라는 만큼 본 평가 영상을 순번대로 채운다.
#    eval: pilot = 시험 1회차 / test = 테스트(보고용) / unused = 쓰지 않음(Dirty 재평가 등 새 독립 표본 후보)
#    test_weight = 칸 모집단 N / 칸 테스트 수
N_TEST <- 4
sample_276 <- sample_276 |>
  mutate(eval_order = case_when(set == "pilot" & round == 1 ~ NA_real_,
                                set == "pilot" ~ cell_rank,            # 2회차 몫이 먼저
                                TRUE ~ 100 + cell_rank)) |>
  group_by(period, party) |>
  mutate(eval = case_when(is.na(eval_order) ~ "pilot",
                          rank(eval_order, na.last = "keep") <= N_TEST ~ "test",
                          TRUE ~ "unused"),
         test_weight = ifelse(eval == "test", cell_N / sum(eval == "test"), NA_real_)) |>
  ungroup() |>
  select(-eval_order)

reserve <- ranked |> filter(set %in% c("reserve", "dev_excluded")) |> arrange(period, party, cell_rank) |> select(all_of(cols))

write_csv(sample_276, "data/coding_sample_276.csv")
write_csv(reserve, "data/coding_sample_reserve.csv")

# 확인용 출력
cat("표본", nrow(sample_276), "개 (시험", sum(sample_276$set == "pilot"), "/ 본", sum(sample_276$set == "main"), ")\n")
cat("평가 사용: 시험 1회차", sum(sample_276$eval == "pilot"), "/ 테스트", sum(sample_276$eval == "test"),
    "/ 쓰지 않음", sum(sample_276$eval == "unused"), "\n\n")
print(as.data.frame(sample_276 |> filter(eval == "test") |> count(period, party) |>
  tidyr::pivot_wider(names_from = party, values_from = n, values_fill = 0)))
print(as.data.frame(sample_276 |> count(period, party, set) |>
  tidyr::pivot_wider(names_from = set, values_from = n, values_fill = 0) |>
  left_join(distinct(sample_276, period, party, cell_N), by = c("period", "party"))))
