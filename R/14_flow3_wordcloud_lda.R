# 14_flow3_wordcloud_lda.R — 흐름 3(비상계엄 정당 비교) 계엄 영상의 워드클라우드와 LDA 토픽
#   입력: data/flow3_docs.csv (scripts/flow3_select.py, 655개: 2024-12-03 ~ 2025-06-02, 계엄 키워드 1번 이상)
#         대상 채널(2026-12-10 결정): 정당 채널 전 기간 + 4구간 후보 채널은 대선 구간(2025-04-04~)만
#         (in_sample()과 같은 규칙). 조국혁신당·정의당은 정당 채널만. 정당 채널 566 + 후보 채널 89
#         data/tokens_nouns.csv, data/analysis_corpus.csv, dict/lda_generic.csv
#   필터: filter_tokens() + 해시태그 잡음 '권한대행'·'김선민'(조국혁신당 제목 #김선민 대표권한대행)
#         LDA에는 dict/lda_generic.csv 일반어도 뺌(R/08과 같음). 워드클라우드는 일반어를 남기되 국민·대통령 등은 뺌
#   어휘(LDA): 5개 이상 영상에 나오고 영상의 40% 이하에 나오는 단어. 남은 토큰 5개 미만 영상은 제외
#   k 선택: 주 분석 k = 8 (2026-12-10 팀 결정). ldatuning 4지표 합(k 4~16, R/08과 같은 방식)은 k = 14를 고르지만
#         네 지표가 서로 다른 k를 골라(Griffiths·Arun 16, CaoJuan 14, Deveaud 5) 일관성(NPMI)·seed 안정성·
#         해석 가능성을 함께 보고 정함. 근거는 R/14c → output/flow3/k_compare/k_compare_summary.md.
#         lda_k_selection.csv에 ldatuning 표를 남기고 auto_pick(4지표 합 최대)·used(주 분석) 열로 표시
#   추정: Gibbs, seed 2026, burnin 500, iter 2000
#   출력: output/flow3/ 아래
#     fig_wordcloud_all.png, fig_wordcloud_party.png   워드클라우드 (전체, 정당별)
#     word_freq_party.csv                              정당별 상위 50어
#     lda_k_selection.csv                              k별 지표
#     fig_lda_top20.png, lda_topic_terms.csv           토픽별 beta 상위 20어
#     lda_topic_docs.csv                               토픽별 주 토픽 문서 수 (전체·정당·국면·채널)
#     lda_topic_examples.csv                           토픽별 대표 영상 5개 (gamma 상위, 제목·정당)
#     lda_doc_topics.csv                               영상별 1·2순위 토픽과 gamma (여러 토픽 혼합 확인용)
#     lda_model.rds

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels)
  library(ldatuning); library(ggplot2); library(ggwordcloud)
})
source("R/stopwords.R")

SEED <- 2026
FONT <- "Malgun Gothic"
# ggwordcloud는 글자 폭을 기본 장치로 재는데, 윈도우 글꼴 목록에 없으면 다른 글꼴로 재서 단어가 겹친다
if (.Platform$OS.type == "windows") windowsFonts(`Malgun Gothic` = windowsFont("Malgun Gothic"))
OUT <- "output/flow3"
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)
party_levels <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")
party_col <- c("더불어민주당" = "#1F5FAD", "국민의힘" = "#D7262E", "조국혁신당" = "#0A6FB5",
               "개혁신당" = "#E8731C", "정의당" = "#C9A400")

docs <- read_csv("data/flow3_docs.csv", show_col_types = FALSE) |>
  left_join(read_csv("data/analysis_corpus.csv", show_col_types = FALSE, col_select = c(id, title)), by = "id") |>
  mutate(party = factor(party, party_levels))

noise <- c("권한대행", "김선민")
tokens <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  semi_join(docs, by = "id") |>
  filter_tokens() |>
  filter(!word %in% noise) |>
  left_join(select(docs, id, party, phase), by = "id")

# ---- 워드클라우드 ----
wc_drop <- c("국민", "대통령", "대한민국", "후보", "대표", "정치", "생각", "지금", "오늘", "말씀")
freq_all <- tokens |> filter(!word %in% wc_drop) |> count(word, sort = TRUE) |> slice_head(n = 100)
p_all <- ggplot(freq_all, aes(label = word, size = n, colour = n)) +
  geom_text_wordcloud(seed = 1234, family = FONT, eccentricity = 1) +
  scale_size_area(max_size = 22) + scale_colour_gradient(low = "#8FA8C8", high = "#13315C") +
  labs(title = sprintf("계엄 관련 숏츠 상위 100어 (2024-12-03 ~ 2025-06-02, 영상 %d개)", nrow(docs)),
       subtitle = "정당 채널 + 대선 구간(2025-04-04~) 후보 채널") +
  theme_minimal(base_family = FONT, base_size = 13)
ggsave(file.path(OUT, "fig_wordcloud_all.png"), p_all, width = 9, height = 7, dpi = 200, device = ragg::agg_png)

freq_party <- tokens |> filter(!word %in% wc_drop) |> count(party, word, sort = TRUE) |>
  group_by(party) |> slice_head(n = 50) |> mutate(rel = n / max(n)) |> ungroup()
write_excel_csv(freq_party, file.path(OUT, "word_freq_party.csv"))
n_party <- docs |> count(party)
p_party <- ggplot(freq_party, aes(label = word, size = rel, colour = party)) +
  geom_text_wordcloud(seed = 1234, family = FONT) +
  scale_size_area(max_size = 12) + scale_colour_manual(values = party_col, guide = "none") +
  facet_wrap(~ party, ncol = 3, labeller = as_labeller(setNames(
    sprintf("%s (%d)", n_party$party, n_party$n), n_party$party))) +
  labs(title = "정당별 계엄 관련 숏츠 상위 50어 (괄호 = 영상 수)") +
  theme_minimal(base_family = FONT, base_size = 13) + theme(strip.text = element_text(face = "bold"))
ggsave(file.path(OUT, "fig_wordcloud_party.png"), p_party, width = 12, height = 8, dpi = 200, device = ragg::agg_png)

# ---- LDA ----
generic <- read_csv("dict/lda_generic.csv", show_col_types = FALSE)$word
tk <- tokens |> filter(!word %in% generic)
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
K <- 8  # 주 분석 k (팀 결정, 위 머리말)
write_excel_csv(tun |> mutate(auto_pick = topics == K_AUTO, used = topics == K, docs_used = nrow(dtm), vocab = ncol(dtm)),
                file.path(OUT, "lda_k_selection.csv"))
message(sprintf("k = %d (ldatuning 4지표 합 최대 k = %d)", K, K_AUTO))

m <- LDA(dtm, k = K, method = "Gibbs", control = list(seed = SEED, burnin = 500, iter = 2000))
saveRDS(m, file.path(OUT, "lda_model.rds"))
beta <- tidy(m, matrix = "beta")
gamma <- tidy(m, matrix = "gamma")

top20 <- beta |> group_by(topic) |> slice_max(beta, n = 20, with_ties = FALSE) |> ungroup()
write_excel_csv(top20 |> group_by(topic) |>
                  summarise(top20 = paste(term, collapse = ", "), .groups = "drop"),
                file.path(OUT, "lda_topic_terms.csv"))
# 그림 제목줄은 팀이 확정한 토픽 이름(dict/flow3_topic_names.csv, 12-11). k나 토픽 번호가 바뀌면 이름 파일도 다시 정함
topic_names <- read_csv("dict/flow3_topic_names.csv", show_col_types = FALSE)
topic_lab <- if (nrow(topic_names) == K) paste0(topic_names$topic, ". ", topic_names$name) else paste0("토픽 ", 1:K)
p_beta <- top20 |> mutate(term = reorder_within(term, beta, topic)) |>
  ggplot(aes(beta, term, fill = factor(topic))) + geom_col(show.legend = FALSE) +
  scale_y_reordered() + facet_wrap(~ factor(topic, 1:K, topic_lab), scales = "free", ncol = 4) +
  labs(x = "beta (토픽 안 단어 확률)", y = NULL, title = sprintf("계엄 관련 숏츠 LDA 토픽별 상위 20어 (k = %d)", K)) +
  theme_minimal(base_family = FONT, base_size = 10)
ggsave(file.path(OUT, "fig_lda_top20.png"), p_beta, width = 13, height = 3.2 * ceiling(K / 4) + 1,
       dpi = 200, device = ragg::agg_png, limitsize = FALSE)

# 영상별 1·2순위 토픽 (한 영상에 여러 토픽이 섞인 정도)
ranked <- gamma |> group_by(document) |> arrange(desc(gamma), .by_group = TRUE) |>
  summarise(topic1 = topic[1], gamma1 = gamma[1], topic2 = topic[2], gamma2 = gamma[2], .groups = "drop") |>
  left_join(select(docs, id, party, phase, actor, date, title), by = c("document" = "id"))
write_excel_csv(ranked |> mutate(across(starts_with("gamma"), \(x) round(x, 3))), file.path(OUT, "lda_doc_topics.csv"))

counts <- bind_rows(
  ranked |> count(topic = topic1) |> mutate(group = "전체"),
  ranked |> count(topic = topic1, group = as.character(party)),
  ranked |> count(topic = topic1, group = paste0("국면:", phase)),
  ranked |> count(topic = topic1, group = paste0("채널:", actor))
) |> pivot_wider(names_from = group, values_from = n, values_fill = 0) |>
  left_join(gamma |> group_by(topic) |> summarise(mean_gamma = round(mean(gamma), 3)), by = "topic") |>
  left_join(ranked |> group_by(topic = topic1) |> summarise(mixed = sum(gamma2 >= 0.5 * gamma1)), by = "topic")
write_excel_csv(counts, file.path(OUT, "lda_topic_docs.csv"))

examples <- gamma |> group_by(topic) |> slice_max(gamma, n = 5, with_ties = FALSE) |> ungroup() |>
  left_join(select(docs, id, party, actor, phase, date, title), by = c("document" = "id")) |>
  transmute(topic, id = document, gamma = round(gamma, 3), party, actor, phase, date, title)
write_excel_csv(examples, file.path(OUT, "lda_topic_examples.csv"))

cat(sprintf("k = %d, 문서 %d, 어휘 %d. 2순위 gamma가 1순위의 절반 이상인 영상 %d개 (%.0f%%)\n",
            K, nrow(dtm), ncol(dtm), sum(ranked$gamma2 >= 0.5 * ranked$gamma1), 100 * mean(ranked$gamma2 >= 0.5 * ranked$gamma1)))
print(as.data.frame(counts))
