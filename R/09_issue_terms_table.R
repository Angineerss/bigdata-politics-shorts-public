# 09_issue_terms_table.R — TF-IDF 순위와 LDA 토픽 순위를 한 표로 합친다 (이슈 목록 결정용)
#   입력: output/tfidf_lda/tfidf_by_period.csv (R/07), output/tfidf_lda/lda_models.rds·lda_topics_by_period.csv (R/08),
#         output/tokens/top100_by_period.csv (R/06, 단순 빈도 순위)
#   대상 단어: 구간별 TF-IDF 상위 100개 ∪ LDA 토픽별 상위 15개 (full_join)
#   LDA 열: 단어의 beta가 가장 큰 토픽, 그 토픽 안 순위(lda_rank), beta, 토픽 비중, 토픽 상위 단어
#   출력: output/issue/issue_terms_by_period.csv
#   정렬: 구간 → 두 방법 중 더 좋은 순위(best_rank) → TF-IDF 순위

suppressPackageStartupMessages({ library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels) })

tfidf <- read_csv("output/tfidf_lda/tfidf_by_period.csv", show_col_types = FALSE, col_types = cols(period = "c")) |>
  select(period, label, word, tfidf_rank = rank, tf_idf, n, n_docs, doc_share, n_periods)
freq <- read_csv("output/tokens/top100_by_period.csv", show_col_types = FALSE, col_types = cols(period = "c")) |>
  select(period, word, freq_rank = rank)
topics <- read_csv("output/tfidf_lda/lda_topics_by_period.csv", show_col_types = FALSE, col_types = cols(period = "c")) |>
  select(period, topic, topic_prevalence = prevalence, topic_main_docs = n_main_docs, topic_words = top_words)
models <- readRDS("output/tfidf_lda/lda_models.rds")

# 단어마다 beta가 가장 큰 토픽과 그 토픽 안 순위
lda <- bind_rows(lapply(names(models), function(p) {
  tidy(models[[p]], matrix = "beta") |>
    group_by(topic) |> mutate(lda_rank = rank(-beta, ties.method = "first")) |> ungroup() |>
    group_by(term) |> slice_max(beta, n = 1, with_ties = FALSE) |> ungroup() |>
    transmute(period = p, word = term, topic, lda_rank, beta = signif(beta, 3))
})) |>
  left_join(topics, by = c("period", "topic"))

labels <- distinct(tfidf, period, label)

tbl <- full_join(filter(tfidf, tfidf_rank <= 100),
                 filter(lda, lda_rank <= 15) |> select(period, word),
                 by = c("period", "word")) |>
  select(period, word) |>
  left_join(select(tfidf, -label), by = c("period", "word")) |>
  left_join(lda, by = c("period", "word")) |>
  left_join(freq, by = c("period", "word")) |>
  left_join(labels, by = "period") |>
  mutate(in_tfidf100 = !is.na(tfidf_rank) & tfidf_rank <= 100,
         in_lda15 = !is.na(lda_rank) & lda_rank <= 15,
         both = in_tfidf100 & in_lda15,
         best_rank = pmin(tfidf_rank, lda_rank * 100 / 15, na.rm = TRUE),
         lda_topic = ifelse(is.na(topic), NA, paste0(period, "-T", topic))) |>
  arrange(period, desc(both), best_rank, tfidf_rank) |>
  select(period, label, word, both, tfidf_rank, tf_idf, lda_topic, lda_rank, beta,
         freq_rank, n, n_docs, doc_share, n_periods,
         topic_prevalence, topic_main_docs, topic_words)

write_excel_csv(tbl, "output/issue/issue_terms_by_period.csv")
print(count(tbl, period, both))
cat("saved: output/issue/issue_terms_by_period.csv\n")
