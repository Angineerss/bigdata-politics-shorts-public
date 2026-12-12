# 07_tfidf_by_period.R — 확정 5개 구간별 TF-IDF 상위 단어 (이슈 후보 목록용, 연구설계 4장 1단계)
#   입력: data/tokens_nouns.csv (R/05_tokenize.R), data/analysis_corpus.csv
#   표본: in_sample() (정당 채널 + 대선 구간 해당 후보 채널)
#   필터: R/stopwords.R의 filter_tokens() (1글자·숫자·불용어 제외)
#   방법: 구간 하나를 TF-IDF의 '문서'로 본다 (문서 5개). 한 구간에 몰린 단어가 위로 온다.
#         소수 영상에서만 반복된 단어(한 영상 안 반복, 노래 가사 등)를 막으려고
#         구간 안에서 max(3, 구간 문서의 1%) 개 이상 영상에 나온 단어만 순위에 넣는다.
#   출력: output/tfidf_lda/tfidf_by_period.csv       (긴 형식: 구간, 순위, 단어, 빈도, 문서 수, 문서 비율, tf, idf, tf_idf, 나온 구간 수)
#         output/tfidf_lda/tfidf_by_period_wide.csv  (순위 × 구간, 검토용 상위 30개)

suppressPackageStartupMessages({ library(readr); library(dplyr); library(tidyr); library(tidytext) })
source("R/periods.R")
source("R/stopwords.R")

corpus <- read_csv("data/analysis_corpus.csv", show_col_types = FALSE,
                   col_select = c(id, actor_type, actor_name, date)) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period)) |>
  select(id, period)

n_docs_period <- count(corpus, period, name = "period_docs")

tokens <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  filter_tokens() |>
  inner_join(corpus, by = "id")

cnt <- tokens |>
  group_by(period, word) |>
  summarise(n = n(), n_docs = n_distinct(id), .groups = "drop") |>
  left_join(n_docs_period, by = "period")

tfidf <- cnt |>
  bind_tf_idf(word, period, n) |>
  group_by(word) |> mutate(n_periods = n_distinct(period)) |> ungroup() |>
  filter(n_docs >= pmax(3, ceiling(period_docs * 0.01))) |>
  group_by(period) |>
  arrange(desc(tf_idf), desc(n), .by_group = TRUE) |>
  slice_head(n = 100) |>
  mutate(rank = row_number(), doc_share = round(n_docs / period_docs, 4)) |>
  ungroup() |>
  left_join(select(periods, period, label), by = "period") |>
  transmute(period, label, rank, word, n, n_docs, period_docs, doc_share,
            tf = signif(tf, 4), idf = round(idf, 4), tf_idf = signif(tf_idf, 4), n_periods)

write_excel_csv(tfidf, "output/tfidf_lda/tfidf_by_period.csv")

wide <- tfidf |>
  filter(rank <= 30) |>
  mutate(cell = paste0(word, "(", n_docs, ")"), col = paste0(period, "_", label)) |>
  select(rank, col, cell) |>
  pivot_wider(names_from = col, values_from = cell)
write_excel_csv(wide, "output/tfidf_lda/tfidf_by_period_wide.csv")

print(wide, n = 30, width = 200)
cat("saved: output/tfidf_lda/tfidf_by_period.csv, output/tfidf_lda/tfidf_by_period_wide.csv\n")
