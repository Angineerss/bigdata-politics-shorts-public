# 14b_flow3_lda_party_only.R — 흐름 3 LDA 민감도판: 정당 채널만 (12-08 주 분석 규칙, k = 8)
#   주 분석(R/14, 대선 구간 후보 채널 포함 655개)과 같은 전처리·어휘 규칙·추정 설정, 같은 k = 8(12-10 결정).
#   ldatuning 표는 참고로 남김(auto_pick·used 열). 워드클라우드 없음. R/14를 먼저 돌려야 함(토픽 대응용)
#   입력: data/flow3_docs.csv 중 actor == "정당채널" (566개), output/flow3/lda_model.rds
#   출력: output/flow3_sens_party/ (lda_k_selection, lda_topic_terms, fig_lda_top20, lda_doc_topics,
#         lda_topic_docs(전체·정당·국면), lda_topic_examples, lda_model.rds,
#         topic_match_main.csv: 주 분석 토픽마다 이 판에서 가장 비슷한 토픽과 beta 코사인(공통 어휘 기준))
#   판단 근거 (2026-12-10): 주 분석 대상 범위에 대선 구간 후보 채널을 넣으면서, 이전 주 분석
#   (정당 채널만)을 민감도판으로 남겨 후보 채널을 넣어 토픽 구성이 달라지는지 본다.
#   (12-09의 '4구간 후보 채널 포함' 민감도판 output/flow3_sens_cand/는 새 주 분석과 거의 겹쳐 대체함)

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels)
  library(ldatuning); library(ggplot2)
})
source("R/stopwords.R")

SEED <- 2026
FONT <- "Malgun Gothic"
OUT <- "output/flow3_sens_party"
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)

docs <- read_csv("data/flow3_docs.csv", show_col_types = FALSE) |>
  filter(actor == "정당채널") |>
  left_join(read_csv("data/analysis_corpus.csv", show_col_types = FALSE, col_select = c(id, title)), by = "id")

noise <- c("권한대행", "김선민")
generic <- read_csv("dict/lda_generic.csv", show_col_types = FALSE)$word
tk <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  semi_join(docs, by = "id") |> filter_tokens() |>
  filter(!word %in% noise, !word %in% generic)
vocab <- tk |> distinct(id, word) |> count(word, name = "df") |>
  filter(df >= 5, df <= 0.4 * nrow(docs)) |> pull(word)
dtm_tbl <- tk |> filter(word %in% vocab) |> count(id, word)
keep <- dtm_tbl |> group_by(id) |> summarise(len = sum(n)) |> filter(len >= 5) |> pull(id)
dtm <- dtm_tbl |> filter(id %in% keep) |> cast_dtm(id, word, n)
message(sprintf("DTM: 문서 %d/%d, 어휘 %d", nrow(dtm), nrow(docs), ncol(dtm)))

norm01 <- function(x) if (diff(range(x)) == 0) rep(0, length(x)) else (x - min(x)) / diff(range(x))
tun <- FindTopicsNumber(dtm, topics = 4:16,
                        metrics = c("Griffiths2004", "CaoJuan2009", "Arun2010", "Deveaud2014"),
                        method = "Gibbs", control = list(seed = SEED, burnin = 200, iter = 600),
                        mc.cores = 1L, verbose = FALSE) |>
  mutate(score = norm01(Griffiths2004) + norm01(Deveaud2014) - norm01(CaoJuan2009) - norm01(Arun2010)) |>
  arrange(topics)
K_AUTO <- tun$topics[which.max(tun$score)]
K <- 8  # 주 분석과 같은 k (12-10 결정)
write_excel_csv(tun |> mutate(auto_pick = topics == K_AUTO, used = topics == K, docs_used = nrow(dtm), vocab = ncol(dtm)),
                file.path(OUT, "lda_k_selection.csv"))

m <- LDA(dtm, k = K, method = "Gibbs", control = list(seed = SEED, burnin = 500, iter = 2000))
saveRDS(m, file.path(OUT, "lda_model.rds"))
beta <- tidy(m, matrix = "beta"); gamma <- tidy(m, matrix = "gamma")

top20 <- beta |> group_by(topic) |> slice_max(beta, n = 20, with_ties = FALSE) |> ungroup()
write_excel_csv(top20 |> group_by(topic) |> summarise(top20 = paste(term, collapse = ", "), .groups = "drop"),
                file.path(OUT, "lda_topic_terms.csv"))
p_beta <- top20 |> mutate(term = reorder_within(term, beta, topic)) |>
  ggplot(aes(beta, term, fill = factor(topic))) + geom_col(show.legend = FALSE) +
  scale_y_reordered() + facet_wrap(~ factor(paste0("토픽 ", topic), paste0("토픽 ", 1:K)), scales = "free", ncol = 4) +
  labs(x = "beta", y = NULL, title = sprintf("민감도판(정당 채널만) LDA 상위 20어 (k = %d)", K)) +
  theme_minimal(base_family = FONT, base_size = 10)
ggsave(file.path(OUT, "fig_lda_top20.png"), p_beta, width = 13, height = 3.2 * ceiling(K / 4) + 1,
       dpi = 200, device = ragg::agg_png, limitsize = FALSE)

ranked <- gamma |> group_by(document) |> arrange(desc(gamma), .by_group = TRUE) |>
  summarise(topic1 = topic[1], gamma1 = gamma[1], topic2 = topic[2], gamma2 = gamma[2], .groups = "drop") |>
  left_join(select(docs, id, party, phase, actor, date, title), by = c("document" = "id"))
write_excel_csv(ranked |> mutate(across(starts_with("gamma"), \(x) round(x, 3))), file.path(OUT, "lda_doc_topics.csv"))

counts <- bind_rows(
  ranked |> count(topic = topic1) |> mutate(group = "전체"),
  ranked |> count(topic = topic1, group = party),
  ranked |> count(topic = topic1, group = paste0("국면:", phase))
) |> pivot_wider(names_from = group, values_from = n, values_fill = 0)
write_excel_csv(counts, file.path(OUT, "lda_topic_docs.csv"))

examples <- gamma |> group_by(topic) |> slice_max(gamma, n = 5, with_ties = FALSE) |> ungroup() |>
  left_join(select(docs, id, party, actor, phase, date, title), by = c("document" = "id")) |>
  transmute(topic, id = document, gamma = round(gamma, 3), party, actor, phase, date, title)
write_excel_csv(examples, file.path(OUT, "lda_topic_examples.csv"))

# ---- 주 분석(R/14)과 토픽 대응 ----
main <- readRDS("output/flow3/lda_model.rds")
v <- intersect(m@terms, main@terms)
Bm <- exp(main@beta); colnames(Bm) <- main@terms
Bs <- exp(m@beta); colnames(Bs) <- m@terms
A <- Bm[, v]; B <- Bs[, v]
cs <- (A / sqrt(rowSums(A^2))) %*% t(B / sqrt(rowSums(B^2)))
top6 <- function(Bx, t) paste(colnames(Bx)[order(Bx[t, ], decreasing = TRUE)[1:6]], collapse = ", ")
match_tbl <- tibble(main_topic = seq_len(nrow(cs)), sens_topic = apply(cs, 1, which.max),
                    cosine = round(apply(cs, 1, max), 3)) |>
  group_by(sens_topic) |> mutate(shared = n() > 1) |> ungroup() |>
  mutate(main_top6 = sapply(main_topic, \(t) top6(Bm, t)), sens_top6 = sapply(sens_topic, \(t) top6(Bs, t)))
write_excel_csv(match_tbl, file.path(OUT, "topic_match_main.csv"))
print(as.data.frame(match_tbl))

cat(sprintf("k = %d (ldatuning 4지표 합 최대 k = %d), 문서 %d, 어휘 %d, 2순위 gamma >= 1순위 절반 %.0f%%\n",
            K, K_AUTO, nrow(dtm), ncol(dtm), 100 * mean(ranked$gamma2 >= 0.5 * ranked$gamma1)))
print(as.data.frame(counts))
