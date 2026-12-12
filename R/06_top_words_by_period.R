# 06_top_words_by_period.R — 확정 5개 구간별 명사 빈도 상위 100개
#   입력: data/tokens_nouns.csv (R/05_tokenize.R), data/analysis_corpus.csv
#   표본: in_sample() (정당 채널 + 대선 구간 해당 후보 채널)
#   필터: R/stopwords.R의 filter_tokens() (1글자·숫자·불용어 제외)
#   출력: output/tokens/top100_by_period.csv       (긴 형식: 구간, 순위, 단어, 빈도, 문서 수, 문서 비율)
#         output/tokens/top100_by_period_wide.csv  (순위 × 구간, "단어(빈도)" 형식, 검토용)
#   문서 비율(doc_share) = 그 단어가 나온 문서 수 / 구간 문서 수. 구간마다 문서 수가 달라 비교할 때는 이 값을 본다.

suppressPackageStartupMessages({ library(readr); library(dplyr); library(tidyr) })
source("R/periods.R")
source("R/stopwords.R")

corpus <- read_csv("data/analysis_corpus.csv", show_col_types = FALSE,
                   col_select = c(id, actor_type, actor_name, date)) |>
  mutate(period = assign_period(date)) |>
  filter(in_sample(actor_type, actor_name, period)) |>
  select(id, period)

n_docs_period <- count(corpus, period, name = "period_docs")
print(n_docs_period)

tokens <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  filter_tokens() |>
  inner_join(corpus, by = "id")

top <- tokens |>
  group_by(period, word) |>
  summarise(n = n(), n_docs = n_distinct(id), .groups = "drop") |>
  left_join(n_docs_period, by = "period") |>
  mutate(doc_share = round(n_docs / period_docs, 4)) |>
  group_by(period) |>
  arrange(desc(n), desc(n_docs), word, .by_group = TRUE) |>
  slice_head(n = 100) |>
  mutate(rank = row_number()) |>
  ungroup() |>
  left_join(select(periods, period, label), by = "period") |>
  select(period, label, rank, word, n, n_docs, period_docs, doc_share)

write_excel_csv(top, "output/tokens/top100_by_period.csv")

wide <- top |>
  mutate(cell = paste0(word, "(", n, ")"),
         col = paste0(period, "_", label)) |>
  select(rank, col, cell) |>
  pivot_wider(names_from = col, values_from = cell)
write_excel_csv(wide, "output/tokens/top100_by_period_wide.csv")

cat("saved: output/tokens/top100_by_period.csv, output/tokens/top100_by_period_wide.csv\n")
