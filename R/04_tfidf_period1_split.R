# 04_tfidf_period1_split.R
# 1구간(20대 대선 + 8회 지선)을 둘로 나눠 TF-IDF를 돌려 보고, 합칠 근거가 있는지 확인한다.
#
# 비교 단위 (구간 = TF-IDF의 '문서'):
#   1  20대 대선  2021-11-15 ~ 2022-03-16 (D-90 ~ D+7)
#   1-2 사이   2022-03-17 ~ 2022-05-01 (참고용: 대선 뒤 ~ 지선 급증 전)
#   2  8회 지선   2022-05-02 ~ 2022-06-08 (급증 시작 주 ~ D+7)
#   3  22대 총선  2024-03-11 ~ 2024-04-17
#   4  계엄~21대 대선 2024-12-02 ~ 2025-06-10
#   5  9회 지선   2026-05-04 ~ 2026-06-10
# 두 가지 표본으로 본다.
#   A. 설계대로: 정당 채널 + 대선 구간(1, 4)의 후보 채널
#   B. 정당 채널만: 1구간에 후보 채널이 많아 차이가 부풀려지는지 확인
# 출력
#   data/tokens_nouns.csv                 문서별 명사 (KoNLP, 다음 분석에서 재사용)
#   output/tfidf_lda/tfidf_period1_split_top.csv    구간별 TF-IDF 상위 25개 (A, B)
#   output/tfidf_lda/tfidf_period1_split_sim.csv    구간 간 코사인 유사도(단어 빈도 비율) + 상위 50개 겹침

suppressPackageStartupMessages({
  library(dplyr); library(readr); library(tidyr); library(tidytext); library(stringr); library(KoNLP)
})

# 2026-12-04: 확정 구간(R/periods.R)으로 다시 실행. 구간 번호는 확정안을 따르고
# (1 = 20대 대선, 2 = 8회 지선, 3 = 22대 총선, 4 = 계엄~21대 대선, 5 = 9회 지선),
# 참고용으로 1·2구간 사이 기간("1-2 사이")을 더한다.
source("R/periods.R")
fixed_periods <- periods
periods <- bind_rows(
  fixed_periods |> mutate(label = as.character(label)) |> select(period, label, start, end),
  tibble(period = "1-2 사이", label = "대선~지선 사이",
         start = as.Date("2022-03-17"), end = as.Date("2022-05-01"))
) |> arrange(start)
cand_periods <- candidate_periods

# 1. 명사 추출 (캐시) -------------------------------------------------
tok_path <- "data/tokens_nouns.csv"
corpus <- read_csv("data/analysis_corpus.csv", col_types = cols(.default = "c"), progress = FALSE) |>
  mutate(date = as.Date(date))

if (file.exists(tok_path)) {
  tokens <- read_csv(tok_path, col_types = cols(.default = "c"), progress = FALSE)
} else {
  ud <- read_csv("dict/user_dict.csv", col_types = cols(.default = "c"), progress = FALSE)
  invisible(capture.output(buildDictionary(ext_dic = "sejong", user_dic = as.data.frame(ud), replace_usr_dic = TRUE)))
  clean <- function(x) x |> str_replace_all("#\\S+", " ") |> str_replace_all("[^가-힣A-Za-z0-9 ]", " ") |> str_squish()
  docs <- clean(corpus$doc)
  nouns <- lapply(seq_along(docs), function(i) {
    if (i %% 500 == 0) message(i, "/", length(docs))
    if (!nzchar(docs[i])) return(character())
    tryCatch(unlist(extractNoun(docs[i])), error = function(e) character())
  })
  tokens <- tibble(id = rep(corpus$id, lengths(nouns)), word = unlist(nouns))
  write_excel_csv(tokens, tok_path)
}

stop_words <- c("여러분", "우리", "오늘", "이번", "지금", "정말", "하나", "생각", "말씀", "얘기", "이야기",
                "때문", "사람", "국민여러분", "그것", "이것", "저희", "거기", "여기", "누구", "무엇", "어디",
                "다음", "가지", "정도", "자체", "부분", "경우", "문제", "shorts", "Shorts", "SHORTS",
                "감사", "안녕", "진짜", "그때", "하게", "해서", "하기", "하지", "들이", "니다")
tokens <- tokens |>
  filter(nchar(word) >= 2, !str_detect(word, "^[0-9]+$"), !word %in% stop_words)

# 2. 구간 배정 ---------------------------------------------------------
assign_period <- function(d) {
  out <- rep(NA_character_, length(d))
  for (i in seq_len(nrow(periods))) out[d >= periods$start[i] & d <= periods$end[i]] <- periods$period[i]
  out
}
docs <- corpus |>
  mutate(period = assign_period(date)) |>
  filter(!is.na(period)) |>
  select(id, party, actor_type, actor_name, period)

sample_A <- docs |> filter(in_sample(actor_type, actor_name, period))
sample_B <- docs |> filter(actor_type == "party")

run <- function(sample, tag) {
  cnt <- sample |> inner_join(tokens, by = "id") |> count(period, word, name = "n")
  ndoc <- sample |> count(period, name = "n_docs")
  tfidf <- cnt |> bind_tf_idf(word, period, n)
  top <- tfidf |> group_by(period) |> slice_max(tf_idf, n = 25, with_ties = FALSE) |>
    mutate(rank = row_number()) |> ungroup() |> mutate(sample = tag)

  # 코사인 유사도: 구간별 단어 비율 벡터 (전체 빈도 상위 2,000개 단어)
  vocab <- cnt |> group_by(word) |> summarise(n = sum(n)) |> slice_max(n, n = 2000, with_ties = FALSE) |> pull(word)
  m <- cnt |> filter(word %in% vocab) |> group_by(period) |> mutate(p = n / sum(n)) |> ungroup() |>
    select(period, word, p) |> pivot_wider(names_from = word, values_from = p, values_fill = 0)
  mat <- as.matrix(m[, -1]); rownames(mat) <- m$period
  cs <- (mat %*% t(mat)) / (sqrt(rowSums(mat^2)) %o% sqrt(rowSums(mat^2)))
  # 빈도 상위 50개 단어 겹침
  top50 <- cnt |> group_by(period) |> slice_max(n, n = 50, with_ties = FALSE) |> summarise(w = list(word))
  ov <- outer(top50$period, top50$period, Vectorize(function(a, b)
    length(intersect(top50$w[[which(top50$period == a)]], top50$w[[which(top50$period == b)]]))))
  dimnames(ov) <- list(top50$period, top50$period)
  sim <- as_tibble(as.table(cs), .name_repair = ~ c("p1", "p2", "cosine")) |>
    left_join(as_tibble(as.table(ov), .name_repair = ~ c("p1", "p2", "top50_overlap")), by = c("p1", "p2")) |>
    mutate(sample = tag)
  list(top = top, sim = sim, ndoc = ndoc |> mutate(sample = tag), cs = cs)
}

A <- run(sample_A, "A_설계(정당+대선후보)")
B <- run(sample_B, "B_정당채널만")
write_excel_csv(bind_rows(A$top, B$top) |> left_join(periods |> select(period, label), by = "period"),
                "output/tfidf_lda/tfidf_period1_split_top.csv")
write_excel_csv(bind_rows(A$sim, B$sim), "output/tfidf_lda/tfidf_period1_split_sim.csv")

# 3. 출력 --------------------------------------------------------------
options(width = 220)
for (r in list(A, B)) {
  cat("\n==========", unique(r$top$sample), "==========\n")
  print(as.data.frame(r$ndoc |> left_join(periods |> select(period, label), by = "period")), row.names = FALSE)
  wide <- r$top |> filter(rank <= 20) |> select(period, rank, word) |>
    pivot_wider(names_from = period, values_from = word)
  print(as.data.frame(wide), row.names = FALSE)
  cat("\n코사인 유사도 (단어 비율):\n"); print(round(r$cs, 3))
}
