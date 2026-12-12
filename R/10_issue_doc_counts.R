# 10_issue_doc_counts.R — 구간별 이슈마다 관련 문서가 분석할 만큼 있는지 센다
#   목적: 구간별 이슈를 고를 때, 정당 비교가 가능한 만큼 문서가 있는 이슈만 남기기 위한 근거
#   입력: data/analysis_corpus.csv (doc = 제목 + 교정 자막 [+ OCR]), dict/issue_keywords.csv,
#         output/tfidf_lda/lda_doc_topics.csv (R/08, 문서별 주 토픽)
#   표본: in_sample() (정당 채널 + 대선 구간 해당 후보 채널), 2구간 제외
#   방향 (2026-12-04 원석 결정)
#     - "그 선거에만 나오는 키워드" 조건을 없앴다. TF-IDF로 구별되는 단어는 원래 나오는 문서가 적어서
#       이슈마다 30개 안팎밖에 안 잡혔다. 경제·청년·여성 같은 일반어도 키워드로 쓰고,
#       여러 선거에 공통으로 쓰는 이슈(kind = 공통)와 그 선거의 이슈(kind = 선거별)를 함께 센다.
#     - 키워드가 1번 이상 나온 문서(n_kw1)를 세고, 정밀도를 확인한 뒤 쓰기로 했다.
#       확인 결과(dict/issue_relevance_labels.csv, 738건): 일반어 이슈는 키워드 1번짜리 문서의 정밀도가
#       대부분 0.1~0.4(지나가는 언급)이고, 2번 이상은 0.7~1.0이다. 그래서 n_kw2를 기본 지표로 제안한다
#       (팀 확인 필요). 고유명사 이슈(후보 의혹, 정권심판·김건희, 비상계엄·내란)는 1번짜리도 0.89 이상.
#     - 2구간(8회 지선)은 정당 비교가 안 돼서 뺀다: 213개 중 민주당이 202개, 국민의힘 11개, 정의당 0개.
#   세는 방법
#     ① 키워드: doc에 이슈 키워드(정규식)가 1번 이상 → n_kw1, 2번 이상 → n_kw2 (정밀도 확인 후 제안 지표)
#     ② LDA: 주 토픽이 그 이슈의 토픽인 문서 → n_lda (참고. 키워드가 놓친 문서를 찾는 데 씀)
#   충분 기준(잠정, 팀 확인 필요): 그 이슈 문서가 20개 이상인 정당이 2개 이상 (sufficient는 n_kw1로 계산.
#     n_kw2 기준 정당별 수는 issue_doc_counts_by_party.csv)
#     (정당 비교가 연구 질문이고 메시지 기능이 3개라서, 정당 칸이 20개는 돼야 기능별로 평균 7개 안팎이 남음)
#   한 문서가 여러 이슈에 동시에 들어갈 수 있다(이슈별로 따로 셈).
#   출력: output/issue/issue_doc_counts.csv          구간 × 이슈 요약
#         output/issue/issue_doc_counts_by_party.csv 구간 × 이슈 × 정당 (n_kw1, n_kw2)
#         output/issue/issue_coverage.csv            구간별 이슈에 하나라도 걸린 문서 비율, 여러 이슈에 걸린 비율
#         output/issue/issue_precision_sample.csv    이슈별 n_kw1 무작위 20개 + 키워드 앞뒤 문맥 (정밀도 판정용)
#         output/issue/issue_lda_only_examples.csv   LDA로만 잡히고 키워드는 없는 문서 8개 (키워드 보강용)
#         data/issue_docs.csv                  문서 × 이슈 (n_match >= 1), 표본 추출에 씀
#         output/issue/issue_precision.csv           이슈별 정밀도 (키워드 1번짜리 / 2번 이상), 관련 문서 추정치

suppressPackageStartupMessages({ library(readr); library(dplyr); library(tidyr); library(stringr) })
source("R/periods.R")

EXCLUDE_PERIODS <- "2"
MIN_PARTY_DOCS <- 20; MIN_PARTIES <- 2
N_PRECISION <- 20

kw <- read_csv("dict/issue_keywords.csv", show_col_types = FALSE,
               col_types = cols(.default = "c")) |>
  filter(!period %in% EXCLUDE_PERIODS)

corpus <- read_csv("data/analysis_corpus.csv", show_col_types = FALSE,
                   col_select = c(id, party, actor_type, actor_name, date, title, doc)) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period), !period %in% EXCLUDE_PERIODS) |>
  mutate(doc = coalesce(doc, title))

doctop <- read_csv("output/tfidf_lda/lda_doc_topics.csv", show_col_types = FALSE,
                   col_types = cols(period = "c", id = "c", topic = "i", gamma = "d"))

n_period <- count(corpus, period, name = "n_period")

# 키워드 앞뒤 40자: 정밀도 판정 때 제목만으로는 모르는 경우가 많아 문맥을 같이 본다
context_of <- function(doc, pattern, width = 40) {
  loc <- str_locate(doc, pattern)
  ifelse(is.na(loc[, 1]), NA_character_,
         str_sub(doc, pmax(1, loc[, 1] - width), loc[, 2] + width))
}

hits <- bind_rows(lapply(seq_len(nrow(kw)), function(i) {
  r <- kw[i, ]
  d <- filter(corpus, period == r$period)
  topics <- if (is.na(r$lda_topics)) integer(0) else as.integer(str_split(r$lda_topics, ";")[[1]])
  lda_ids <- doctop$id[doctop$period == r$period & doctop$topic %in% topics]
  tibble(period = r$period, kind = r$kind, issue = r$issue, id = d$id, party = d$party,
         title = d$title, doc = d$doc,
         n_match = str_count(d$doc, r$pattern), in_lda = d$id %in% lda_ids,
         has_lda = length(topics) > 0, pattern = r$pattern)
}))

by_party <- hits |>
  group_by(period, kind, issue, party) |>
  summarise(n_kw1 = sum(n_match >= 1), n_kw2 = sum(n_match >= 2), .groups = "drop")

summary <- hits |>
  group_by(period, kind, issue) |>
  summarise(n_kw1 = sum(n_match >= 1), n_kw2 = sum(n_match >= 2),
            n_lda = ifelse(first(has_lda), sum(in_lda), NA_integer_),
            n_both = ifelse(first(has_lda), sum(in_lda & n_match >= 1), NA_integer_),
            .groups = "drop") |>
  mutate(n_lda_only = n_lda - n_both, n_kw_only = ifelse(is.na(n_lda), NA, n_kw1 - n_both)) |>
  left_join(n_period, by = "period") |>
  left_join(by_party |> group_by(period, issue) |>
              summarise(n_parties20 = sum(n_kw1 >= MIN_PARTY_DOCS),
                        n_parties10 = sum(n_kw1 >= 10),
                        party_kw1 = paste0(party, " ", n_kw1, collapse = " / "), .groups = "drop"),
            by = c("period", "issue")) |>
  left_join(distinct(periods, period, label) |> mutate(label = as.character(label)), by = "period") |>
  mutate(share_kw1 = round(n_kw1 / n_period, 3),
         sufficient = n_parties20 >= MIN_PARTIES) |>
  select(period, label, kind, issue, n_period, n_kw1, share_kw1, n_kw2, n_lda, n_both,
         n_lda_only, n_kw_only, n_parties20, n_parties10, sufficient, party_kw1) |>
  arrange(period, desc(n_kw1))

# 구간마다 이슈에 하나라도 걸린 문서 비율 (나머지는 '기타'), 2개 이상 이슈에 걸린 비율
coverage <- hits |> filter(n_match >= 1) |> count(period, id, name = "n_issues") |>
  right_join(distinct(corpus, period, id), by = c("period", "id")) |>
  mutate(n_issues = coalesce(n_issues, 0L)) |>
  group_by(period) |>
  summarise(n_period = n(), n_any = sum(n_issues >= 1), n_multi = sum(n_issues >= 2),
            share_any = round(n_any / n_period, 3), share_multi_of_any = round(n_multi / n_any, 3),
            .groups = "drop")

set.seed(2026)
precision <- hits |> filter(n_match >= 1) |> group_by(period, issue) |>
  slice_sample(n = N_PRECISION) |> ungroup() |>
  mutate(matched = sapply(str_extract_all(doc, pattern), \(m) paste(unique(m), collapse = ";")),
         context = context_of(doc, pattern),
         relevant = NA_character_, note = NA_character_) |>
  select(period, issue, party, id, n_match, matched, title, context, relevant, note)

set.seed(2026)
lda_only <- hits |> filter(in_lda, n_match == 0) |> group_by(period, issue) |>
  slice_sample(n = 8) |> ungroup() |> select(period, issue, party, id, title)

issue_docs <- hits |> filter(n_match >= 1) |> select(period, kind, issue, id, party, n_match)

# 정밀도: dict/issue_relevance_labels.csv(사람·AI가 문맥을 읽고 이슈 관련 여부를 판정한 표, 문서 × 이슈)
#   지금 키워드로 걸리는 문서 중 판정된 것만 써서, 키워드 1번짜리와 2번 이상을 나눠 계산한다.
#   관련 = 그 숏츠가 이슈에 대해 한 문장 이상 주장·약속·비판을 함. 지나가는 언급(구호 나열, 인사말)이나
#   다른 뜻(주거래, 인사드립니다, 회복지원)은 관련 없음.
labels <- read_csv("dict/issue_relevance_labels.csv", show_col_types = FALSE,
                   col_types = cols(.default = "c"))
precision_tbl <- hits |> filter(n_match >= 1) |>
  inner_join(select(labels, period, issue, id, relevant), by = c("period", "issue", "id")) |>
  mutate(match_grp = ifelse(n_match >= 2, "kw2", "kw1_only")) |>
  group_by(period, kind, issue) |>
  summarise(n_labeled = n(), prec = round(mean(relevant == "y"), 2),
            n_lab_1 = sum(match_grp == "kw1_only"),
            prec_1 = round(mean(relevant[match_grp == "kw1_only"] == "y"), 2),
            n_lab_2 = sum(match_grp == "kw2"),
            prec_2 = round(mean(relevant[match_grp == "kw2"] == "y"), 2), .groups = "drop") |>
  left_join(select(summary, period, issue, n_kw1, n_kw2), by = c("period", "issue")) |>
  # 관련 문서 추정치: 1번짜리 × 1번 정밀도 + 2번 이상 × 2번 이상 정밀도 (표본이 작아 대략값)
  mutate(est_relevant = round((n_kw1 - n_kw2) * coalesce(prec_1, prec) + n_kw2 * coalesce(prec_2, prec)))
write_excel_csv(precision_tbl, "output/issue/issue_precision.csv")

write_excel_csv(summary, "output/issue/issue_doc_counts.csv")
write_excel_csv(by_party, "output/issue/issue_doc_counts_by_party.csv")
write_excel_csv(coverage, "output/issue/issue_coverage.csv")
write_excel_csv(precision, "output/issue/issue_precision_sample.csv")
write_excel_csv(lda_only, "output/issue/issue_lda_only_examples.csv")
write_excel_csv(issue_docs, "data/issue_docs.csv")

options(width = 200)
print(as.data.frame(select(summary, period, kind, issue, n_kw1, share_kw1, n_kw2, n_lda, n_both,
                           n_parties20, sufficient, party_kw1)), right = FALSE)
print(as.data.frame(coverage))
print(as.data.frame(precision_tbl), right = FALSE)
