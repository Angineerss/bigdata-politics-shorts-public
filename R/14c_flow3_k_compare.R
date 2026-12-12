# 14c_flow3_k_compare.R — 흐름 3 LDA 토픽 수(k) 비교: k 4~16을 같은 조건으로 추정해 여러 지표로 평가
#   입력: R/14와 같은 DTM (data/flow3_docs.csv 655개, 같은 전처리·어휘 규칙), output/flow3/lda_k_selection.csv
#   추정: Gibbs, burnin 500, iter 2000 (R/14와 같음). seed 2026 + 안정성 확인용 seed 1, 2
#   지표 (k마다):
#     tuning_score   R/14의 ldatuning 4지표 합 (k 4~16 안에서 0~1로 맞춘 값이라 범위 안 상대 비교만)
#     npmi           토픽 상위 10어의 문서 공출현 NPMI 평균 (-1~1, 클수록 단어끼리 같은 영상에 함께 나옴 = 해석 쉬움)
#     exclusivity    상위 10어의 beta / 모든 토픽 beta 합 평균 (클수록 토픽끼리 단어가 덜 겹침)
#     stability      seed 2026 모형의 토픽마다 seed 1·2 모형에서 가장 비슷한 토픽과의 beta 코사인 평균 (클수록 재현됨)
#     gamma1_median  영상별 1순위 토픽 gamma 중앙값, mixed_share 2순위 gamma ≥ 1순위 절반인 영상 비율
#                    (k가 작을수록 기계적으로 유리하므로 같은 k끼리만 의미 있음, 참고용)
#     min_docs       1순위 토픽으로 가장 적은 문서 수 (너무 작으면 해석할 영상이 부족)
#     party_top_share 토픽마다 가장 많은 정당의 몫, 그 평균 (정당 구분이 토픽에 드러나는 정도, RQ3 관심사)
#   출력: output/flow3/k_compare/k_metrics.csv, k_topic_terms.csv(k별 토픽 상위 10어·문서 수·최다 정당), fig_k_metrics.png

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels)
  library(ggplot2); library(parallel)
})
source("R/stopwords.R")

FONT <- "Malgun Gothic"
OUT <- "output/flow3/k_compare"
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)
KS <- 4:16
SEEDS <- c(2026, 1, 2)

docs <- read_csv("data/flow3_docs.csv", show_col_types = FALSE)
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
message(sprintf("DTM: 문서 %d, 어휘 %d", nrow(dtm), ncol(dtm)))

# ---- 추정 (k × seed, 병렬) ----
grid <- expand.grid(k = KS, seed = SEEDS)
cl <- makeCluster(min(7, detectCores() - 1))
invisible(clusterEvalQ(cl, library(topicmodels)))
clusterExport(cl, "dtm")
fits <- parLapply(cl, seq_len(nrow(grid)), function(i, grid) {
  LDA(dtm, k = grid$k[i], method = "Gibbs",
      control = list(seed = grid$seed[i], burnin = 500, iter = 2000))
}, grid = grid)
stopCluster(cl)
get_fit <- function(k, seed) fits[[which(grid$k == k & grid$seed == seed)]]

# ---- 지표 ----
X <- as.matrix(dtm) > 0                       # 문서 × 단어 출현 여부 (열 순서 = dtm$dimnames$Terms)
dimnames(X) <- NULL
N <- nrow(X)
co <- crossprod(X * 1)                        # 단어 쌍 공출현 문서 수
df <- diag(co)
stopifnot(identical(get_fit(4, 2026)@terms, dtm$dimnames$Terms))
npmi_topic <- function(words) {
  idx <- match(words, dtm$dimnames$Terms); stopifnot(!anyNA(idx)); vals <- c()
  for (a in 1:(length(idx) - 1)) for (b in (a + 1):length(idx)) {
    pij <- co[idx[a], idx[b]] / N
    vals <- c(vals, if (pij == 0) -1 else log(pij / ((df[idx[a]] / N) * (df[idx[b]] / N))) / -log(pij))
  }
  mean(vals)
}
cosine_best <- function(A, B) {               # A의 토픽마다 B에서 가장 비슷한 토픽과의 코사인
  An <- A / sqrt(rowSums(A^2)); Bn <- B / sqrt(rowSums(B^2))
  mean(apply(An %*% t(Bn), 1, max))
}
doc_party <- tibble(id = rownames(dtm)) |> left_join(select(docs, id, party), by = "id")

metrics <- list(); terms <- list()
for (k in KS) {
  m <- get_fit(k, 2026)
  B <- exp(m@beta)                             # 토픽 × 단어 확률
  colnames(B) <- m@terms
  top10 <- lapply(1:k, \(t) m@terms[order(B[t, ], decreasing = TRUE)[1:10]])
  excl <- mean(sapply(1:k, \(t) { w <- match(top10[[t]], m@terms); mean(B[t, w] / colSums(B[, w, drop = FALSE])) }))
  G <- m@gamma
  srt <- t(apply(G, 1, sort, decreasing = TRUE))
  topic1 <- max.col(G, ties.method = "first")
  dp <- doc_party |> mutate(topic = topic1)
  party_share <- dp |> count(topic, party) |> group_by(topic) |>
    summarise(top_party = party[which.max(n)], top_share = max(n) / sum(n), n = sum(n), .groups = "drop")
  stab <- mean(sapply(SEEDS[-1], \(s) cosine_best(B, exp(get_fit(k, s)@beta))))
  npmi_k <- sapply(top10, npmi_topic)           # tibble() 안에서 top10 이름이 열로 덮이므로 먼저 계산
  metrics[[as.character(k)]] <- tibble(
    k = k, npmi = mean(npmi_k), exclusivity = excl, stability = stab,
    gamma1_median = median(srt[, 1]), mixed_share = mean(srt[, 2] >= 0.5 * srt[, 1]),
    min_docs = min(tabulate(topic1, k)), party_top_share = mean(party_share$top_share))
  terms[[as.character(k)]] <- tibble(k = k, topic = 1:k, top10 = sapply(top10, paste, collapse = ", "),
                                     npmi = npmi_k) |>
    left_join(party_share, by = "topic")
}
tun <- read_csv("output/flow3/lda_k_selection.csv", show_col_types = FALSE) |> select(k = topics, tuning_score = score)
metrics <- bind_rows(metrics) |> left_join(tun, by = "k") |> relocate(tuning_score, .after = k)
write_excel_csv(metrics |> mutate(across(-c(k, min_docs), \(x) round(x, 3))), file.path(OUT, "k_metrics.csv"))
write_excel_csv(bind_rows(terms) |> mutate(across(c(npmi, top_share), \(x) round(x, 3))), file.path(OUT, "k_topic_terms.csv"))

lab <- c(tuning_score = "ldatuning 합 (클수록 좋음)", npmi = "일관성 NPMI (클수록 좋음)",
         exclusivity = "배타성 (클수록 좋음)", stability = "seed 안정성 (클수록 좋음)",
         mixed_share = "혼합 영상 비율 (작을수록 좋음)", party_top_share = "토픽별 최다 정당 몫 평균")
p <- metrics |> pivot_longer(names(lab)) |> mutate(name = factor(lab[name], lab)) |>
  ggplot(aes(k, value)) + geom_line(colour = "#13315C") + geom_point(colour = "#13315C") +
  facet_wrap(~ name, scales = "free_y", ncol = 3) + scale_x_continuous(breaks = KS) +
  labs(x = "토픽 수 k", y = NULL, title = sprintf("계엄 관련 숏츠 LDA: 토픽 수별 평가 지표 (영상 %d개 중 %d개)", nrow(docs), nrow(dtm))) +
  theme_minimal(base_family = FONT, base_size = 11)
ggsave(file.path(OUT, "fig_k_metrics.png"), p, width = 12, height = 6.5, dpi = 200, device = ragg::agg_png)
print(as.data.frame(metrics |> mutate(across(-c(k, min_docs), \(x) round(x, 3)))))
