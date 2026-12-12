# 08_lda_by_period.R — 확정 5개 구간별 LDA 토픽 (이슈 후보 목록용, 연구설계 4장 1단계)
#   입력: data/tokens_nouns.csv (R/05_tokenize.R), data/analysis_corpus.csv
#   표본: in_sample() (정당 채널 + 대선 구간 해당 후보 채널)
#   필터: R/stopwords.R의 filter_tokens() + LDA 전용 선거 일반어 dict/lda_generic.csv
#         (후보·국민·투표처럼 모든 토픽에 나와 토픽을 구분하지 못하는 단어. 인물·정당명은 이슈 단서라 남김)
#   어휘: 구간 안에서 5개 이상 영상에 나오고(2·3구간은 3개), 영상의 40% 이하에 나오는 단어
#   문서: 위 어휘로 남은 토큰이 5개 미만인 영상은 LDA에서 뺌 (건수는 lda_k_selection.csv에 기록)
#   k 선택: ldatuning (Griffiths2004·CaoJuan2009·Arun2010·Deveaud2014)을 k 후보마다 계산하고
#           네 지표를 0~1로 정규화해 (Griffiths+Deveaud) - (CaoJuan+Arun) 합이 가장 큰 k를 쓴다.
#           k 후보는 문서 수에 맞춰 1·5구간 4~16, 2·3구간 3~10, 4구간 6~24
#   추정: Gibbs, seed 2026, burnin 500, iter 2000 (k 선택은 burnin 200, iter 600)
#   출력: output/tfidf_lda/lda_k_selection.csv     구간 × k 지표
#         output/tfidf_lda/lda_topics_by_period.csv 구간 × 토픽 상위 15개 단어(beta), 토픽 비중(gamma 평균), 주 토픽 문서 수
#         output/tfidf_lda/lda_topic_docs.csv       구간 × 토픽 대표 영상 5개 (gamma 상위, 제목)
#         output/tfidf_lda/lda_doc_topics.csv       문서별 주 토픽과 gamma (코딩 표본 추출·검토용)
#         output/tfidf_lda/lda_models.rds           모델 객체 (재현용)

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels); library(ldatuning)
})
source("R/periods.R")
source("R/stopwords.R")

SEED <- 2026
generic <- read_csv("dict/lda_generic.csv", show_col_types = FALSE)$word

corpus <- read_csv("data/analysis_corpus.csv", show_col_types = FALSE,
                   col_select = c(id, party, actor_type, actor_name, date, title)) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period))

tokens <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  filter_tokens() |>
  filter(!word %in% generic) |>
  inner_join(select(corpus, id, period), by = "id")

k_grid <- list("1" = seq(4, 16, 2), "2" = 3:10, "3" = 3:10, "4" = seq(6, 24, 2), "5" = seq(4, 16, 2))
min_docs <- c("1" = 5, "2" = 3, "3" = 3, "4" = 5, "5" = 5)

norm01 <- function(x) if (diff(range(x)) == 0) rep(0, length(x)) else (x - min(x)) / diff(range(x))

sel_all <- list(); topics_all <- list(); docs_all <- list(); doctop_all <- list(); models <- list()

for (p in periods$period) {
  tk <- filter(tokens, period == p)
  n_period <- n_distinct(corpus$id[corpus$period == p])
  vocab <- tk |> distinct(id, word) |> count(word, name = "df") |>
    filter(df >= min_docs[[p]], df <= 0.4 * n_period) |> pull(word)
  dtm_tbl <- tk |> filter(word %in% vocab) |> count(id, word)
  keep <- dtm_tbl |> group_by(id) |> summarise(len = sum(n)) |> filter(len >= 5) |> pull(id)
  dtm <- dtm_tbl |> filter(id %in% keep) |> cast_dtm(id, word, n)
  message(sprintf("구간 %s: 문서 %d/%d, 어휘 %d", p, nrow(dtm), n_period, ncol(dtm)))

  tun <- FindTopicsNumber(dtm, topics = k_grid[[p]],
                          metrics = c("Griffiths2004", "CaoJuan2009", "Arun2010", "Deveaud2014"),
                          method = "Gibbs", control = list(seed = SEED, burnin = 200, iter = 600),
                          mc.cores = 1L, verbose = FALSE)
  tun <- tun |> mutate(score = norm01(Griffiths2004) + norm01(Deveaud2014) -
                         norm01(CaoJuan2009) - norm01(Arun2010))
  k <- tun$topics[which.max(tun$score)]
  sel_all[[p]] <- tun |> mutate(period = p, docs_used = nrow(dtm), docs_period = n_period,
                                vocab = ncol(dtm), chosen = topics == k)
  message(sprintf("  k = %d", k))

  m <- LDA(dtm, k = k, method = "Gibbs", control = list(seed = SEED, burnin = 500, iter = 2000))
  models[[p]] <- m

  beta <- tidy(m, matrix = "beta")
  gamma <- tidy(m, matrix = "gamma")
  main <- gamma |> group_by(document) |> slice_max(gamma, n = 1, with_ties = FALSE) |> ungroup()

  topics_all[[p]] <- beta |> group_by(topic) |> slice_max(beta, n = 15, with_ties = FALSE) |>
    summarise(top_words = paste(term, collapse = ", "), .groups = "drop") |>
    left_join(gamma |> group_by(topic) |> summarise(prevalence = round(mean(gamma), 4)), by = "topic") |>
    left_join(main |> count(topic, name = "n_main_docs"), by = "topic") |>
    mutate(period = p, k = k, n_main_docs = coalesce(n_main_docs, 0L)) |>
    arrange(desc(prevalence))

  docs_all[[p]] <- gamma |> group_by(topic) |> slice_max(gamma, n = 5, with_ties = FALSE) |> ungroup() |>
    left_join(select(corpus, id, party, actor_name, date, title), by = c("document" = "id")) |>
    transmute(period = p, topic, rank = ave(gamma, topic, FUN = function(g) rank(-g, ties.method = "first")),
              id = document, gamma = round(gamma, 3), party, actor_name, date, title)

  doctop_all[[p]] <- main |> transmute(period = p, id = document, topic, gamma = round(gamma, 3))
}

sel <- bind_rows(sel_all)
topics <- bind_rows(topics_all) |>
  left_join(select(periods, period, label), by = "period") |>
  select(period, label, k, topic, prevalence, n_main_docs, top_words)
write_excel_csv(sel, "output/tfidf_lda/lda_k_selection.csv")
write_excel_csv(topics, "output/tfidf_lda/lda_topics_by_period.csv")
write_excel_csv(bind_rows(docs_all), "output/tfidf_lda/lda_topic_docs.csv")
write_excel_csv(bind_rows(doctop_all), "output/tfidf_lda/lda_doc_topics.csv")
saveRDS(models, "output/tfidf_lda/lda_models.rds")

print(sel |> filter(chosen) |> select(period, topics, docs_used, docs_period, vocab))
cat("saved: output/tfidf_lda/lda_k_selection.csv, lda_topics_by_period.csv, lda_topic_docs.csv, lda_doc_topics.csv, lda_models.rds\n")
