# 11_issues_by_party.R — 구간별 표를 정당별로 나눈다 (구간 × 정당 × 이슈 / 단어 / 토픽)
#   목적: "기간마다 정당이 어떤 이슈를 얼마나 다루나"를 한눈에 보는 표. 이슈 선정·코딩 표본 배분의 근거
#   입력: data/analysis_corpus.csv, data/tokens_nouns.csv, data/issue_docs.csv (R/10),
#         dict/issue_keywords.csv, output/tfidf_lda/lda_models.rds·lda_topics_by_period.csv (R/08)
#   표본: in_sample() (정당 채널 + 대선 구간 해당 후보 채널), 2구간 제외 (R/10과 같음: 213개 중 민주당 202개)
#   이 스크립트는 R/10의 결과를 읽기만 한다. R/10이나 키워드 사전이 바뀌면 R/10 → 이 스크립트 순서로 다시 실행
#
#   ① 이슈 × 정당: 이슈 문서 수와 그 정당 문서 중 비율
#      세는 기준(issue_selection.md 3장 제안, 팀 확인 필요): 키워드 2번 이상,
#      단 고유명사 이슈(ISSUES_KW1: 1번짜리 정밀도 0.89 이상)는 1번 이상 → n_rule
#      share = n_rule / 그 구간 그 정당 문서 수. 정당마다 숏츠 수가 크게 달라서 비율로 비교한다(설계 6장)
#      정당 문서가 MIN_PARTY_DOCS 미만이면 small_party = TRUE (비율이 몇 개 영상으로 크게 흔들림)
#   ② TF-IDF × 정당: 구간마다 정당 하나를 '문서'로 본 TF-IDF. 같은 시기에 그 정당만 많이 쓴 단어
#      구간 안 그 정당 영상 중 max(3, 그 정당 문서의 2%)개 이상에 나온 단어만
#   ③ LDA 토픽 × 정당: 정당 영상 중 주 토픽이 그 토픽인 비율(main_share, 넓은 표에 씀)과
#      R/08 모델의 토픽 비중(gamma) 정당 평균(mean_gamma). 둘 다 정당별 합은 1
#   출력: output/issue/party_issue_share.csv        긴 형식 (구간, 이슈, 정당, 문서 수, n_kw1, n_kw2, n_rule, share)
#         output/issue/party_issue_share_wide.csv   구간·이슈 × 정당, "n_rule (비율%)" 검토용
#         output/tfidf_lda/party_tfidf_by_period.csv    구간 × 정당 TF-IDF 상위 30개
#         output/tfidf_lda/party_tfidf_by_period_wide.csv
#         output/tfidf_lda/party_lda_topic_share.csv    구간 × 토픽 × 정당 (n_main, main_share, mean_gamma, 긴 형식)
#         output/tfidf_lda/party_lda_topic_share_wide.csv 구간·토픽(상위어) × 정당, 주 토픽 영상 비율%

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels)
})
source("R/periods.R")
source("R/stopwords.R")

EXCLUDE_PERIODS <- "2"
ISSUES_KW1 <- c("후보 의혹·정치보복", "정권심판·김건희", "비상계엄·내란")
MIN_PARTY_DOCS <- 30
PARTY_ORDER <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")

corpus <- read_csv("data/analysis_corpus.csv", show_col_types = FALSE,
                   col_select = c(id, party, actor_type, actor_name, date)) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period), !period %in% EXCLUDE_PERIODS) |>
  select(id, party, period)

party_docs <- count(corpus, period, party, name = "party_docs")
labels <- distinct(periods, period, label) |> mutate(label = as.character(label))

# ① 이슈 × 정당 -----------------------------------------------------------
kw <- read_csv("dict/issue_keywords.csv", show_col_types = FALSE, col_types = cols(.default = "c")) |>
  filter(!period %in% EXCLUDE_PERIODS) |>
  distinct(period, issue, kind)

issue_docs <- read_csv("data/issue_docs.csv", show_col_types = FALSE,
                       col_types = cols(period = "c", n_match = "i", .default = "c")) |>
  filter(!period %in% EXCLUDE_PERIODS) |>
  semi_join(corpus, by = c("id", "period"))

issue_party <- kw |>
  inner_join(party_docs, by = "period", relationship = "many-to-many") |>
  left_join(issue_docs |>
              mutate(rule_hit = ifelse(issue %in% ISSUES_KW1, n_match >= 1, n_match >= 2)) |>
              group_by(period, issue, party) |>
              summarise(n_kw1 = sum(n_match >= 1), n_kw2 = sum(n_match >= 2),
                        n_rule = sum(rule_hit), .groups = "drop"),
            by = c("period", "issue", "party")) |>
  mutate(across(c(n_kw1, n_kw2, n_rule), \(x) coalesce(x, 0L)),
         rule = ifelse(issue %in% ISSUES_KW1, "kw1", "kw2"),
         share = round(n_rule / party_docs, 3),
         small_party = party_docs < MIN_PARTY_DOCS,
         party = factor(party, levels = PARTY_ORDER)) |>
  left_join(labels, by = "period") |>
  arrange(period, kind, issue, party) |>
  select(period, label, kind, issue, rule, party, party_docs, small_party, n_kw1, n_kw2, n_rule, share)

write_excel_csv(issue_party, "output/issue/party_issue_share.csv")

# 정당 열마다 "n (비율%)". 구간마다 첫 행에 정당 문서 수(문서가 적은 정당은 * 표시)
issue_wide <- bind_rows(
  issue_party |> distinct(period, label, party, party_docs, small_party) |>
    mutate(kind = "", issue = "(정당 문서 수)", rule = "", ord = 0,
           cell = paste0(party_docs, ifelse(small_party, "*", ""))),
  issue_party |> mutate(ord = 1, cell = sprintf("%d (%.0f%%)", n_rule, share * 100))
) |>
  select(period, label, ord, kind, issue, rule, party, cell) |>
  arrange(party) |>
  pivot_wider(names_from = party, values_from = cell) |>
  arrange(period, ord, kind, issue) |>
  select(-ord)
write_excel_csv(issue_wide, "output/issue/party_issue_share_wide.csv", na = "")

# ② TF-IDF × 정당 ----------------------------------------------------------
tokens <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  filter_tokens() |>
  inner_join(corpus, by = "id")

party_tfidf <- tokens |>
  mutate(doc_key = paste(period, party, sep = "|")) |>
  group_by(period, party, doc_key, word) |>
  summarise(n = n(), n_docs = n_distinct(id), .groups = "drop") |>
  group_by(period) |>
  group_modify(\(d, k) bind_tf_idf(d, word, doc_key, n)) |>
  ungroup() |>
  left_join(party_docs, by = c("period", "party")) |>
  filter(n_docs >= pmax(3, ceiling(party_docs * 0.02))) |>
  group_by(period, party) |>
  arrange(desc(tf_idf), desc(n), .by_group = TRUE) |>
  slice_head(n = 30) |>
  mutate(rank = row_number(), doc_share = round(n_docs / party_docs, 3)) |>
  ungroup() |>
  left_join(labels, by = "period") |>
  transmute(period, label, party = factor(party, levels = PARTY_ORDER), party_docs, rank, word,
            n, n_docs, doc_share, tf_idf = signif(tf_idf, 4)) |>
  arrange(period, party, rank)
write_excel_csv(party_tfidf, "output/tfidf_lda/party_tfidf_by_period.csv")

tfidf_wide <- party_tfidf |>
  mutate(cell = paste0(word, "(", n_docs, ")"), col = paste0(period, "_", party)) |>
  select(rank, col, cell) |>
  pivot_wider(names_from = col, values_from = cell)
write_excel_csv(tfidf_wide, "output/tfidf_lda/party_tfidf_by_period_wide.csv", na = "")

# ③ LDA 토픽 × 정당 ---------------------------------------------------------
models <- readRDS("output/tfidf_lda/lda_models.rds")
topics <- read_csv("output/tfidf_lda/lda_topics_by_period.csv", show_col_types = FALSE,
                   col_types = cols(period = "c", topic = "i", .default = "?"))

gamma <- bind_rows(lapply(setdiff(names(models), EXCLUDE_PERIODS), function(p) {
  tidy(models[[p]], matrix = "gamma") |> mutate(period = p)
})) |>
  rename(id = document) |>
  inner_join(corpus, by = c("id", "period"))

# Gibbs LDA의 gamma는 고르게 퍼져서(4구간은 대부분 3~5%) 정당 차이가 작게 보인다.
# 그래서 '주 토픽(gamma 최대)이 그 토픽인 영상 비율'(main_share)을 같이 내고, 넓은 표는 main_share로 만든다.
# 분모 = 그 구간 그 정당에서 LDA에 들어간 영상 수 (토큰이 적어 LDA에서 빠진 영상 제외)
main <- gamma |> group_by(period, id) |> slice_max(gamma, n = 1, with_ties = FALSE) |> ungroup()
lda_docs <- distinct(gamma, period, party, id) |> count(period, party, name = "lda_docs")

lda_party <- gamma |>
  group_by(period, party, topic) |>
  summarise(mean_gamma = mean(gamma), .groups = "drop") |>
  left_join(count(main, period, party, topic, name = "n_main"), by = c("period", "party", "topic")) |>
  left_join(lda_docs, by = c("period", "party")) |>
  mutate(n_main = coalesce(n_main, 0L), main_share = round(n_main / lda_docs, 3)) |>
  left_join(select(topics, period, topic, prevalence, top_words), by = c("period", "topic")) |>
  left_join(labels, by = "period") |>
  mutate(party = factor(party, levels = PARTY_ORDER), mean_gamma = round(mean_gamma, 4),
         words5 = sapply(strsplit(top_words, ", "), \(w) paste(head(w, 5), collapse = ", "))) |>
  arrange(period, desc(prevalence), party) |>
  select(period, label, topic, words5, prevalence, party, lda_docs, n_main, main_share, mean_gamma)
write_excel_csv(lda_party, "output/tfidf_lda/party_lda_topic_share.csv")

lda_wide <- lda_party |>
  mutate(cell = round(main_share * 100, 1)) |>
  select(period, label, topic, words5, prevalence, party, cell) |>
  arrange(party) |>
  pivot_wider(names_from = party, values_from = cell) |>
  arrange(period, desc(prevalence))
write_excel_csv(lda_wide, "output/tfidf_lda/party_lda_topic_share_wide.csv", na = "")

options(width = 220)
print(as.data.frame(issue_wide), right = FALSE)
cat("saved: output/issue/party_issue_share*.csv, output/tfidf_lda/party_tfidf_by_period*.csv, party_lda_topic_share*.csv\n")
