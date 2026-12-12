# 15_issue_share_bar.R — 결과물 4: 선거별 이슈 언급 비중 누적 막대그래프 (연구질문 2)
#
# 입력
#   output/llm/llm_videos_period_all.csv  선거 구간 영상 3,520개 (status == "ok"만, R/13과 같은 분모)
#   data/issue_docs.csv                   문서 × 이슈 (n_match)
#   dict/final_issues.csv                 구간별 최종 이슈 10개 (결정 3)
# 규칙 (팀 결정, output/issue/issue_selection.md 8장)
#   - 키워드 2번 이상, 고유명사 이슈 3개만 1번 이상 (R/13과 같음)
#   - 여러 이슈에 걸린 영상은 이슈마다 셈 (결정 4, 중복 집계)
#   - 세로축 '이슈 언급 비중' = 그 이슈 언급 수 ÷ (그 정당·구간의 최종 이슈 언급 수 합 + 최종 이슈가 없는 영상 수)
#     → '기타(최종 이슈 없음)'까지 더하면 막대 하나가 100%
#   - 2구간은 이슈 분석에서 뺌
# 출력 (output/message/)
#   issue_share_bar.csv          구간 × 정당 × 이슈: 언급 수, 이슈 언급 비중, 영상 대비 언급률(중복이라 합이 100% 넘을 수 있음)
#   fig_issue_share_stacked.png  구간별 패널, 가로축 정당, 누적 막대
# 실행: Rscript R/15_issue_share_bar.R (작업 디렉터리 = 프로젝트 폴더, 몇 초)

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(ggplot2)
})

FONT <- "Malgun Gothic"
if (.Platform$OS.type == "windows") windowsFonts(`Malgun Gothic` = windowsFont("Malgun Gothic"))

PARTY_ORDER <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")
ISSUES_KW1 <- c("후보 의혹·정치보복", "정권심판·김건희", "비상계엄·내란")
OTHER <- "기타(최종 이슈 없음)"
OUT <- "output/message"

# 이슈 색은 구간이 달라도 같은 이슈면 같은 색 (경제는 1·4·5구간 공통).
# 같은 패널 안에서 이웃한 색은 validate_palette.js로 확인 (dataviz 기본 팔레트, 라이트 모드)
ISSUE_COLORS <- c(
  "경제·일자리·민생"   = "#257de0",
  "후보 의혹·정치보복" = "#f47230",
  "안보·북한"          = "#00b894",
  "정권심판·김건희"    = "#f2a600",
  "비상계엄·내란"      = "#ee7fac",
  "사법·재판·특검"     = "#008a17",
  "부동산·주거"        = "#ec4647",
  "지역개발·교통"      = "#6a4ce2"
)
ISSUE_COLORS[OTHER] <- "#d9d9d9"

PERIOD_LABEL <- c("1" = "1구간 제20대 대선 (2022)", "3" = "3구간 제22대 총선 (2024)",
                  "4" = "4구간 제21대 대선 (2025)", "5" = "5구간 제9회 지방선거 (2026)")

v <- read_csv("output/llm/llm_videos_period_all.csv", show_col_types = FALSE,
              col_types = cols(period = "c", .default = "c")) |>
  filter(status == "ok", period != "2") |>
  select(id, period, party)

kw <- read_csv("dict/final_issues.csv", show_col_types = FALSE, col_types = cols(.default = "c")) |>
  select(period, issue)

iv <- read_csv("data/issue_docs.csv", show_col_types = FALSE,
               col_types = cols(period = "c", n_match = "i", .default = "c")) |>
  semi_join(kw, by = c("period", "issue")) |>
  filter(ifelse(issue %in% ISSUES_KW1, n_match >= 1, n_match >= 2)) |>
  select(period, issue, id) |>
  inner_join(v, by = c("id", "period"))

n_party <- count(v, period, party, name = "n_videos")
n_none <- v |> anti_join(distinct(iv, id, period), by = c("id", "period")) |>
  count(period, party, name = "n") |> mutate(issue = OTHER)

shares <- iv |> count(period, party, issue, name = "n") |>
  bind_rows(n_none) |>
  complete(nesting(period, party), issue, fill = list(n = 0L)) |>
  semi_join(bind_rows(kw, distinct(kw, period) |> mutate(issue = OTHER)), by = c("period", "issue")) |>
  left_join(n_party, by = c("period", "party")) |>
  group_by(period, party) |>
  mutate(mention_total = sum(n),
         share = n / mention_total,                                      # 이슈 언급 비중 (막대 하나 = 100%)
         pct_of_videos = ifelse(issue == OTHER, NA_real_, n / n_videos)) |>  # 영상 대비 언급률 (참고)
  ungroup() |>
  mutate(party = factor(party, levels = PARTY_ORDER),
         issue = factor(issue, levels = names(ISSUE_COLORS))) |>
  arrange(period, party, issue)

write_csv(shares |> mutate(share = round(share, 4), pct_of_videos = round(pct_of_videos, 4)),
          file.path(OUT, "issue_share_bar.csv"))

plot_df <- shares |>
  mutate(period_label = factor(PERIOD_LABEL[period], levels = PERIOD_LABEL),
         label = ifelse(issue != OTHER & share >= 0.04, sprintf("%.0f%%", 100 * share), ""))
bar_n <- distinct(plot_df, period_label, party, n_videos)

p <- ggplot(plot_df, aes(x = party, y = share, fill = issue)) +
  geom_col(width = 0.62, colour = "white", linewidth = 0.5,
           position = position_stack(reverse = TRUE)) +
  geom_text(aes(label = label), position = position_stack(vjust = 0.5, reverse = TRUE),
            size = 3, family = FONT, colour = "white", fontface = "bold") +
  geom_text(data = bar_n, aes(x = party, y = 1.03, label = sprintf("영상 %d", n_videos)),
            inherit.aes = FALSE, size = 2.9, family = FONT, colour = "#5c5c5c", vjust = 0) +
  facet_wrap(~ period_label, ncol = 2, scales = "free_x") +
  scale_fill_manual(values = ISSUE_COLORS, drop = TRUE, name = NULL) +
  scale_y_continuous(labels = function(x) paste0(round(100 * x), "%"),
                     breaks = seq(0, 1, 0.25), expand = expansion(mult = c(0, 0.08))) +
  labs(x = NULL, y = "이슈 언급 비중",
       title = "선거별 이슈 언급 비중 (정당별, 구간별 최종 이슈)",
       caption = paste0("이슈 언급 비중 = 이슈 언급 수 ÷ (최종 이슈 언급 수 합 + 최종 이슈가 없는 영상 수). ",
                        "여러 이슈에 걸린 영상은 이슈마다 셈.\n",
                        "키워드 2번 이상(고유명사 이슈 3개는 1번 이상). 2구간은 제외. ",
                        "4% 미만 칸은 숫자를 생략. 자료: output/message/issue_share_bar.csv")) +
  theme_minimal(base_family = FONT, base_size = 11) +
  theme(panel.grid.major.x = element_blank(), panel.grid.minor = element_blank(),
        panel.grid.major.y = element_line(colour = "#ececec", linewidth = 0.3),
        strip.text = element_text(face = "bold", hjust = 0),
        legend.position = "bottom", plot.caption = element_text(hjust = 0, colour = "#5c5c5c", size = 8),
        plot.title = element_text(face = "bold")) +
  guides(fill = guide_legend(nrow = 2, byrow = TRUE))

ggsave(file.path(OUT, "fig_issue_share_stacked.png"), p, width = 11, height = 8, dpi = 200,
       device = ragg::agg_png, bg = "white")

cat("저장:", file.path(OUT, "issue_share_bar.csv"), ",", file.path(OUT, "fig_issue_share_stacked.png"), "\n")
print(shares |> filter(issue != OTHER) |> select(period, party, issue, n, share) |>
        mutate(share = round(100 * share, 1)), n = 50)
