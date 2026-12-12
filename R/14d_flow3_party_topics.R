# 14d_flow3_party_topics.R — 흐름 3(RQ3) 정당별 토픽 비율과 토픽 워드클라우드 (주 분석 k = 8)
#   입력: output/flow3/lda_model.rds·lda_doc_topics.csv (R/14), data/flow3_docs.csv, data/tokens_nouns.csv,
#         dict/flow3_topic_names.csv (12-11 팀 확정 토픽 이름)
#   지표 두 가지 (한 영상에 토픽이 섞여 있어 둘을 함께 봄, 혼합 영상 75%):
#     share  = 그 정당 영상 중 이 토픽이 1순위(gamma 최대)인 영상의 비율. 정렬·워드클라우드 선택 기준
#     gamma  = 그 정당 영상들의 이 토픽 gamma 평균 (= 정당 발화 중 이 토픽이 차지하는 평균 몫, 혼합 반영)
#   정렬: 표의 토픽 순서는 1순위 영상 수가 많은 순 (전체 표는 전체 기준, 정당별 표는 그 정당 기준)
#   워드클라우드: 단어 가중치 = 영상 d의 단어 w 출현 수 × P(토픽 t | d, w), P ∝ gamma[d, t] · beta[t, w].
#     영상 전체 단어가 아니라 '그 토픽으로 말한 부분'만 세므로 다른 토픽이 섞인 영상도 쓸 수 있다.
#     어휘는 LDA와 같음(R/14 DTM: 일반어·5개 미만 영상 단어 제외)
#   출력: output/flow3/party_topics/
#     party_topic_share.csv        정당 × 토픽 (n, share, gamma, 정당 안 순위), 정당별로 많은 순
#     party_topic_share_wide.csv   토픽(전체 많은 순) × 정당, 칸 = share % (n)
#     party_topic_summary.md       정당별 표 + 전체 표 (보고서·PPT 옮기기용)
#     fig_party_topic_heatmap.png  정당 × 토픽 share 히트맵 (토픽 = 전체 많은 순)
#     fig_wc_top_topic_overall.png 전체에서 1순위 영상이 가장 많은 토픽의 워드클라우드 (모든 정당)
#     fig_wc_top_topic_by_party.png  같은 토픽을 정당별로 나눈 워드클라우드 (같은 토픽, 정당마다 다른 단어)
#     fig_wc_party_own_top.png     정당마다 자기 1위 토픽의 워드클라우드
#     wc_words.csv                 워드클라우드에 쓴 단어 가중치

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(tidytext); library(topicmodels)
  library(ggplot2); library(ggwordcloud)
})
source("R/stopwords.R")

FONT <- "Malgun Gothic"
# ggwordcloud는 글자 폭을 기본 장치로 재는데, 윈도우 글꼴 목록에 없으면 다른 글꼴로 재서 단어가 겹친다
if (.Platform$OS.type == "windows") windowsFonts(`Malgun Gothic` = windowsFont("Malgun Gothic"))
OUT <- "output/flow3/party_topics"
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)
party_levels <- c("더불어민주당", "조국혁신당", "국민의힘", "개혁신당", "정의당")   # 영상 수 순
party_col <- c("더불어민주당" = "#1F5FAD", "국민의힘" = "#D7262E", "조국혁신당" = "#0A6FB5",
               "개혁신당" = "#E8731C", "정의당" = "#C9A400")
N_WC <- 60   # 워드클라우드 단어 수

names_tbl <- read_csv("dict/flow3_topic_names.csv", show_col_types = FALSE) |> select(topic, name)
m <- readRDS("output/flow3/lda_model.rds")
K <- m@k
stopifnot(nrow(names_tbl) == K)
dt <- read_csv("output/flow3/lda_doc_topics.csv", show_col_types = FALSE) |>
  mutate(party = factor(party, party_levels))
lab <- function(t) paste0(t, ". ", names_tbl$name[match(t, names_tbl$topic)])

# ---- 1. 정당 × 토픽 비율 ----
G <- m@gamma; rownames(G) <- m@documents
gamma_long <- as_tibble(G, .name_repair = ~ as.character(1:K)) |>
  mutate(document = m@documents) |>
  pivot_longer(-document, names_to = "topic", values_to = "g") |>
  mutate(topic = as.integer(topic)) |>
  left_join(select(dt, document, party), by = "document")

n_party <- dt |> count(party, name = "party_n")
share <- dt |> count(party, topic = topic1) |>
  complete(party, topic = 1:K, fill = list(n = 0)) |>
  left_join(n_party, by = "party") |>
  mutate(share = n / party_n) |>
  left_join(gamma_long |> group_by(party, topic) |> summarise(gamma = mean(g), .groups = "drop"),
            by = c("party", "topic")) |>
  group_by(party) |> arrange(desc(n), desc(gamma), .by_group = TRUE) |> mutate(rank = row_number()) |> ungroup() |>
  left_join(names_tbl, by = "topic") |>
  select(party, party_n, rank, topic, name, n, share, gamma)
write_excel_csv(share |> mutate(share = round(100 * share, 1), gamma = round(gamma, 3)),
                file.path(OUT, "party_topic_share.csv"))

overall <- dt |> count(topic = topic1, name = "n") |>
  left_join(gamma_long |> group_by(topic) |> summarise(gamma = mean(g)), by = "topic") |>
  arrange(desc(n), desc(gamma)) |> mutate(share = n / sum(n), rank = row_number()) |>
  left_join(names_tbl, by = "topic")
topic_order <- overall$topic

wide <- share |> mutate(cell = sprintf("%.1f (%d)", 100 * share, n)) |>
  select(topic, party, cell) |>
  pivot_wider(names_from = party, values_from = cell) |>
  right_join(overall |> transmute(topic, name, 전체 = sprintf("%.1f (%d)", 100 * share, n)), by = "topic") |>
  mutate(topic = factor(topic, topic_order)) |> arrange(topic) |>
  select(topic, name, 전체, all_of(party_levels))
write_excel_csv(wide, file.path(OUT, "party_topic_share_wide.csv"))

# 요약 md
md <- c("# 흐름 3: 정당별 토픽 비율 (k = 8, `R/14d_flow3_party_topics.R`)", "",
        "share = 그 정당 영상 중 이 토픽이 1순위인 비율(%), 괄호 = 영상 수. gamma = 그 정당 영상의 토픽 비중 평균(혼합 반영).",
        paste0("표 순서는 1순위 영상 수가 많은 순. 영상 수(LDA에 쓴 654개 기준): ",
               paste(sprintf("%s %d", n_party$party, n_party$party_n), collapse = " · "),
               ". 정의당 22개·개혁신당 58개는 칸이 작아 탐색적."), "",
        "## 전체 (토픽 많은 순)", "", "| 순위 | 토픽 | 영상 | % | gamma 평균 |", "|---|---|---|---|---|",
        sprintf("| %d | %s | %d | %.1f | %.3f |", overall$rank, lab(overall$topic), overall$n, 100 * overall$share, overall$gamma), "")
for (p in party_levels) {
  s <- share |> filter(party == p)
  md <- c(md, sprintf("## %s (영상 %d개)", p, s$party_n[1]), "",
          "| 순위 | 토픽 | 영상 | share % | gamma 평균 |", "|---|---|---|---|---|",
          sprintf("| %d | %s | %d | %.1f | %.3f |", s$rank, lab(s$topic), s$n, 100 * s$share, s$gamma), "")
}
md <- c(md, "## 정당 × 토픽 (share %, 괄호 = 영상 수, 토픽은 전체 많은 순)", "",
        paste0("| 토픽 | 전체 | ", paste(party_levels, collapse = " | "), " |"),
        paste0("|", strrep("---|", 2 + length(party_levels))),
        apply(wide, 1, \(r) paste0("| ", r["topic"], ". ", r["name"], " | ", paste(r[c("전체", party_levels)], collapse = " | "), " |")))
writeLines(md, file.path(OUT, "party_topic_summary.md"), useBytes = TRUE)

p_heat <- share |>
  mutate(topic_lab = factor(lab(topic), rev(lab(topic_order))),
         party = factor(party, party_levels)) |>
  ggplot(aes(party, topic_lab, fill = 100 * share)) +
  geom_tile(colour = "white") +
  geom_text(aes(label = sprintf("%.0f%%\n(%d)", 100 * share, n)), size = 3.2, family = FONT, lineheight = 0.9) +
  scale_fill_gradient(low = "#F2F5FA", high = "#13315C", name = "share %") +
  scale_x_discrete(position = "top", labels = sprintf("%s\n(%d)", n_party$party, n_party$party_n)[match(party_levels, n_party$party)]) +
  labs(x = NULL, y = NULL, title = "정당별 계엄 관련 숏츠의 1순위 토픽 비율 (k = 8)",
       subtitle = "토픽은 전체 영상 수가 많은 순. 칸 = 그 정당 영상 중 비율 (영상 수)") +
  theme_minimal(base_family = FONT, base_size = 11) +
  theme(panel.grid = element_blank(), legend.position = "right")
ggsave(file.path(OUT, "fig_party_topic_heatmap.png"), p_heat, width = 10, height = 6, dpi = 200, device = ragg::agg_png)

# ---- 2. 워드클라우드: 토픽으로 말한 부분의 단어 ----
docs <- read_csv("data/flow3_docs.csv", show_col_types = FALSE)
generic <- read_csv("dict/lda_generic.csv", show_col_types = FALSE)$word
cnt <- read_csv("data/tokens_nouns.csv", show_col_types = FALSE) |>
  filter(id %in% m@documents) |> filter_tokens() |>
  filter(!word %in% c("권한대행", "김선민"), !word %in% generic, word %in% m@terms) |>
  count(document = id, word)
B <- exp(m@beta); colnames(B) <- m@terms
post <- cnt |>
  mutate(di = match(document, m@documents), wi = match(word, m@terms))
P <- G[post$di, , drop = FALSE] * t(B[, post$wi, drop = FALSE])   # 단어 토큰마다 토픽 사후확률(정규화 전)
P <- P / rowSums(P)
post_long <- bind_cols(select(post, document, word, n), as_tibble(P, .name_repair = ~ as.character(1:K))) |>
  pivot_longer(as.character(1:K), names_to = "topic", values_to = "p") |>
  mutate(topic = as.integer(topic), w = n * p) |>
  left_join(select(dt, document, party), by = "document")

wc_words <- function(t, by_party = FALSE) {
  x <- post_long |> filter(topic == t)
  if (by_party) x <- group_by(x, party)
  x |> group_by(word, .add = TRUE) |> summarise(weight = sum(w), .groups = "drop_last") |>
    slice_max(weight, n = N_WC, with_ties = FALSE) |> mutate(rel = weight / max(weight)) |> ungroup()
}
top_t <- topic_order[1]
w_all <- wc_words(top_t) |> mutate(set = "전체 1위 토픽", party = "전체", topic = top_t)
w_by <- wc_words(top_t, by_party = TRUE) |> mutate(set = "전체 1위 토픽(정당별)", topic = top_t)
own <- share |> filter(rank == 1) |> select(party, topic)
w_own <- bind_rows(lapply(seq_len(nrow(own)), \(i)
  wc_words(own$topic[i], by_party = TRUE) |> filter(party == own$party[i]) |> mutate(topic = own$topic[i]))) |>
  mutate(set = "정당별 1위 토픽")
write_excel_csv(bind_rows(w_all, w_by, w_own) |> mutate(party = as.character(party), weight = round(weight, 2), rel = round(rel, 3)) |>
                  select(set, party, topic, word, weight, rel), file.path(OUT, "wc_words.csv"))

p1 <- ggplot(w_all, aes(label = word, size = rel, colour = rel)) +
  geom_text_wordcloud(seed = 1234, family = FONT, eccentricity = 1, rm_outside = TRUE) +
  scale_size_area(max_size = 22) + scale_colour_gradient(low = "#8FA8C8", high = "#13315C") +
  labs(title = sprintf("전체에서 가장 많은 토픽: %s", lab(top_t)),
       subtitle = sprintf("1순위 영상 %d개 / %d개. 단어 크기 = 이 토픽으로 말한 부분에서의 빈도", overall$n[1], sum(overall$n))) +
  theme_minimal(base_family = FONT, base_size = 13)
ggsave(file.path(OUT, "fig_wc_top_topic_overall.png"), p1, width = 9, height = 7, dpi = 200, device = ragg::agg_png)

n_top <- share |> filter(topic == top_t)
p2 <- ggplot(w_by |> mutate(party = factor(party, party_levels)), aes(label = word, size = rel, colour = party)) +
  geom_text_wordcloud(seed = 1234, family = FONT, rm_outside = TRUE) +
  scale_size_area(max_size = 11) + scale_colour_manual(values = party_col, guide = "none") +
  facet_wrap(~ party, ncol = 3, labeller = as_labeller(setNames(
    sprintf("%s (1순위 %d개, gamma %.2f)", n_top$party, n_top$n, n_top$gamma), n_top$party))) +
  labs(title = sprintf("같은 토픽, 정당별 단어: %s", lab(top_t)),
       subtitle = "단어 크기 = 그 정당이 이 토픽으로 말한 부분에서의 빈도 (정당 안 상대값). 1순위 영상이 적은 정당은 해석 주의") +
  theme_minimal(base_family = FONT, base_size = 12) + theme(strip.text = element_text(face = "bold"))
ggsave(file.path(OUT, "fig_wc_top_topic_by_party.png"), p2, width = 12, height = 8, dpi = 200, device = ragg::agg_png)

own_lab <- own |> left_join(share |> select(party, topic, n, share), by = c("party", "topic"))
p3 <- ggplot(w_own |> mutate(party = factor(party, party_levels)), aes(label = word, size = rel, colour = party)) +
  geom_text_wordcloud(seed = 1234, family = FONT, rm_outside = TRUE) +
  scale_size_area(max_size = 11) + scale_colour_manual(values = party_col, guide = "none") +
  facet_wrap(~ party, ncol = 3, labeller = as_labeller(setNames(
    sprintf("%s: %s\n(%d개, %.0f%%)", own_lab$party, lab(own_lab$topic), own_lab$n, 100 * own_lab$share), own_lab$party))) +
  labs(title = "정당마다 가장 많은 토픽의 워드클라우드",
       subtitle = "단어 크기 = 그 정당이 그 토픽으로 말한 부분에서의 빈도 (정당 안 상대값)") +
  theme_minimal(base_family = FONT, base_size = 12) + theme(strip.text = element_text(face = "bold"))
ggsave(file.path(OUT, "fig_wc_party_own_top.png"), p3, width = 13, height = 8.5, dpi = 200, device = ragg::agg_png)

cat(readLines(file.path(OUT, "party_topic_summary.md")), sep = "\n")
