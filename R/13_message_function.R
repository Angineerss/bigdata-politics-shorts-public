# 13_message_function.R — 메시지 기능(P·N·D) 집계: 정당 × 구간 포함률, 히트맵, 이슈 결합, 민감도 분석
#   실행: 팀프로젝트 폴더에서  Rscript R/13_message_function.R
#
#   입력
#     output/llm/llm_videos_period_all.csv  영상 3,520개 LLM 분류 (scripts/merge_llm_period.py)
#     output/llm/llm_units_period_all.csv   의미 단위 (민감도·구성비용)
#     data/issue_docs.csv, dict/issue_keywords.csv  이슈 문서 (R/10)
#     dict/final_issues.csv (있으면)          팀이 확정한 구간별 최종 이슈(period, issue). 없으면 사전의 모든 이슈
#
#   지표 (CLAUDE.md 3.4, 방법론 4.5)
#     주 지표 = 영상 유형 포함률: 그 정당·구간 영상 중 P(N, D)가 하나라도 있는 영상 비율. 공격 = N 또는 D
#     Unclassified = P·N·D가 하나도 없는 영상. 분모 = status ok 영상 (결측은 분모에서 뺌)
#     전체 기간 정당 비율은 두 가지: pooled(영상을 모두 합쳐 계산) / period_mean(구간별 비율의 단순 평균,
#     영상이 많은 4구간에 끌려가지 않게)
#     참고 지표 = 의미 단위 구성비(P·N·D 단위 수 / 전체 단위 수). 주 지표가 미정이라 같이 낸다
#     D는 사람 코더 간 α가 기준 미달이라 **탐색적** (표의 note 열과 그림 제목에 표시)
#
#   이슈 결합 (팀 결정 2026-12-07, issue_selection.md 8장)
#     영상별 P·N·D 포함 여부 + 이슈 문서 목록을 id로 결합. 여러 이슈에 걸린 영상은 중복 집계
#     이슈 문서 = 키워드 2번 이상, 고유명사 이슈 3개는 1번 이상 (R/11과 같음). 2구간은 이슈 분석에서 제외
#     정당 비교 = 이슈 문서 10개 이상인 정당이 2개 이상인 이슈만(party_compare = TRUE). 아니면 '이슈 소유'로만 기술
#     한계: 영상에 이슈가 여럿이면 N·D가 어느 이슈를 향한 것인지 구분하지 못함
#
#   민감도 분석 (방법론 4.5)
#     d30      : 구간을 D-30부터로 좁힘
#     no_ocr   : OCR에서만 나온 의미 단위를 빼고 포함 여부를 다시 계산
#     no_review: LLM이 review = 1로 표시한 단위를 빼고 다시 계산
#
#   출력 (output/message/)
#     msg_party_period.csv     구간 × 정당 포함률 (개수 + 비율)
#     msg_party_overall.csv    정당별 전체 기간 (pooled, period_mean)
#     msg_unit_share.csv       구간 × 정당 의미 단위 구성비 (참고 지표)
#     msg_unit_share_overall.csv  정당별 전체 기간 의미 단위 구성비 (pooled, period_mean)
#     msg_issue_party.csv      이슈 × 정당 기능 개수 + 행 비율, party_compare 표시
#     msg_issue_overall.csv    이슈별 전체 정당 합산 포함률
#     msg_sensitivity.csv      구간 × 정당 주 결과와 민감도 결과의 차이(%p)
#     fig_heatmap_party.png         정당 × 메시지 기능 (전체 기간, pooled)
#     fig_heatmap_party_period.png  구간별 정당 × 메시지 기능
#     fig_heatmap_issue_attack.png  정당 비교 이슈의 정당별 공격 포함률
#     msg_summary.md           주요 표 요약 (자동 생성)

suppressPackageStartupMessages({
  library(readr); library(dplyr); library(tidyr); library(ggplot2)
})
source("R/periods.R")

OUT <- "output/message"
dir.create(OUT, showWarnings = FALSE, recursive = TRUE)

PARTY_ORDER <- c("더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당")
FUNCS <- c(P = "자기홍보(P)", N = "시민적 비판(N)", D = "비시민적 공격(D)",
           attack = "공격(N∪D)", unclassified = "미분류")
ISSUE_EXCLUDE_PERIODS <- "2"
ISSUES_KW1 <- c("후보 의혹·정치보복", "정권심판·김건희", "비상계엄·내란")
MIN_ISSUE_PARTY <- 10     # 정당 비교: 이슈 문서 10개 이상인 정당이
MIN_ISSUE_PARTIES <- 2    #           2개 이상
SMALL_CELL <- 30          # 구간 × 정당 영상이 이보다 적으면 small = TRUE
FONT <- "Malgun Gothic"
SEQ <- c("#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e")   # 한 색(파랑) 순차 단계

labels <- periods |> transmute(period, label = paste0(period, "구간 ", as.character(label)))

# 1. 읽기 -------------------------------------------------------------------
v_all <- read_csv("output/llm/llm_videos_period_all.csv", show_col_types = FALSE,
                  col_types = cols(id = "c", period = "c", status = "c", .default = "?"))
stopifnot(!anyDuplicated(v_all$id), nrow(v_all) == 3520)
n_missing <- sum(v_all$status != "ok")
v <- v_all |>
  filter(status == "ok") |>
  mutate(party = factor(party, levels = PARTY_ORDER), date = as.Date(date))

u <- read_csv("output/llm/llm_units_period_all.csv", show_col_types = FALSE,
              col_types = cols(id = "c", period = "c", code = "c", .default = "?"))

# 2. 구간 × 정당 포함률 ---------------------------------------------------------
rates <- function(df, ...) {
  df |>
    group_by(...) |>
    summarise(n_videos = n(),
              n_P = sum(has_P), n_N = sum(has_N), n_D = sum(has_D),
              n_attack = sum(has_attack), n_unclassified = sum(unclassified),
              .groups = "drop") |>
    mutate(across(c(n_P, n_N, n_D, n_attack, n_unclassified),
                  \(x) round(100 * x / n_videos, 1), .names = "pct_{sub('n_', '', .col)}"))
}

party_period <- rates(v, period, party) |>
  left_join(labels, by = "period") |>
  mutate(small = n_videos < SMALL_CELL) |>
  arrange(period, party) |>
  relocate(period, label)
write_excel_csv(party_period, file.path(OUT, "msg_party_period.csv"))

pooled <- rates(v, party) |> mutate(method = "pooled")
period_mean <- party_period |>
  group_by(party) |>
  summarise(n_periods = n(), n_videos = sum(n_videos),
            across(starts_with("pct_"), \(x) round(mean(x), 1)), .groups = "drop") |>
  mutate(method = "period_mean")
party_overall <- bind_rows(pooled, period_mean) |>
  select(method, party, n_videos, n_periods, starts_with("n_"), starts_with("pct_")) |>
  arrange(method, party)
write_excel_csv(party_overall, file.path(OUT, "msg_party_overall.csv"), na = "")

# 3. 의미 단위 구성비 (참고 지표) -------------------------------------------------
unit_share <- u |>
  count(period, party, code) |>
  group_by(period, party) |>
  mutate(n_units = sum(n), share = round(100 * n / n_units, 1)) |>
  ungroup() |>
  pivot_wider(id_cols = c(period, party, n_units), names_from = code,
              values_from = c(n, share), values_fill = 0) |>
  mutate(party = factor(party, levels = PARTY_ORDER)) |>
  left_join(labels, by = "period") |>
  arrange(period, party) |>
  relocate(period, label)
write_excel_csv(unit_share, file.path(OUT, "msg_unit_share.csv"))

# 정당별 전체 기간 구성비: pooled(단위를 모두 합침) / period_mean(구간별 구성비의 단순 평균)
unit_pooled <- u |>
  count(party, code) |>
  group_by(party) |>
  mutate(n_units = sum(n), share = round(100 * n / n_units, 1)) |>
  ungroup() |>
  pivot_wider(id_cols = c(party, n_units), names_from = code, values_from = c(n, share), values_fill = 0) |>
  left_join(count(v, party, name = "n_videos") |> mutate(party = as.character(party)), by = "party") |>
  mutate(method = "pooled", units_per_video = round(n_units / n_videos, 2))
unit_pmean <- unit_share |>
  mutate(party = as.character(party)) |>
  group_by(party) |>
  summarise(n_periods = n(), n_units = sum(n_units),
            across(starts_with("share_"), \(x) round(mean(x), 1)), .groups = "drop") |>
  mutate(method = "period_mean")
unit_overall <- bind_rows(unit_pooled, unit_pmean) |>
  mutate(party = factor(party, levels = PARTY_ORDER)) |>
  select(method, party, n_videos, n_periods, n_units, units_per_video,
         any_of(c("n_P", "n_N", "n_D", "share_P", "share_N", "share_D"))) |>
  arrange(method, party)
write_excel_csv(unit_overall, file.path(OUT, "msg_unit_share_overall.csv"), na = "")

# 4. 이슈 결합 ----------------------------------------------------------------
kw <- read_csv("dict/issue_keywords.csv", show_col_types = FALSE, col_types = cols(.default = "c")) |>
  distinct(period, issue, kind) |>
  filter(!period %in% ISSUE_EXCLUDE_PERIODS)
final_path <- "dict/final_issues.csv"
issue_scope <- "사전의 모든 이슈 (구간별 최종 이슈 미정)"
if (file.exists(final_path)) {
  final <- read_csv(final_path, show_col_types = FALSE, col_types = cols(.default = "c"))
  kw <- semi_join(kw, final, by = c("period", "issue"))
  issue_scope <- sprintf("dict/final_issues.csv의 최종 이슈 %d개", nrow(kw))
}

issue_docs <- read_csv("data/issue_docs.csv", show_col_types = FALSE,
                       col_types = cols(period = "c", n_match = "i", .default = "c")) |>
  semi_join(kw, by = c("period", "issue")) |>
  filter(ifelse(issue %in% ISSUES_KW1, n_match >= 1, n_match >= 2)) |>
  select(period, issue, id)

iv <- issue_docs |>
  inner_join(select(v, id, period, party, has_P, has_N, has_D, has_attack, unclassified),
             by = c("id", "period")) |>
  left_join(kw, by = c("period", "issue"))

issue_party <- rates(iv, period, kind, issue, party) |>
  group_by(period, issue) |>
  mutate(n_parties10 = sum(n_videos >= MIN_ISSUE_PARTY),
         party_compare = n_parties10 >= MIN_ISSUE_PARTIES,
         issue_total = sum(n_videos),
         issue_owner_share = round(100 * n_videos / issue_total, 1)) |>   # 이슈 소유: 그 이슈 영상 중 정당 몫
  ungroup() |>
  mutate(small = n_videos < MIN_ISSUE_PARTY) |>
  left_join(labels, by = "period") |>
  arrange(period, desc(party_compare), kind, issue, party) |>
  relocate(period, label, kind, issue, party_compare, n_parties10, party, issue_total, issue_owner_share)
write_excel_csv(issue_party, file.path(OUT, "msg_issue_party.csv"))

issue_overall <- rates(iv, period, kind, issue) |>
  left_join(distinct(issue_party, period, issue, party_compare, n_parties10), by = c("period", "issue")) |>
  left_join(labels, by = "period") |>
  arrange(period, desc(n_videos)) |>
  relocate(period, label, kind, issue, party_compare, n_parties10)
write_excel_csv(issue_overall, file.path(OUT, "msg_issue_overall.csv"))

# 5. 민감도 분석 ---------------------------------------------------------------
sens_start <- periods |> select(period, sens_start_d30)
v_d30 <- v |> left_join(sens_start, by = "period") |> filter(date >= sens_start_d30)

has_from_units <- function(units) {
  units |>
    group_by(id) |>
    summarise(has_P = as.integer(any(code == "P")), has_N = as.integer(any(code == "N")),
              has_D = as.integer(any(code == "D")), .groups = "drop")
}
recompute <- function(keep_units) {
  h <- has_from_units(keep_units)
  v |>
    select(id, period, party) |>
    left_join(h, by = "id") |>
    mutate(across(c(has_P, has_N, has_D), \(x) coalesce(x, 0L)),
           has_attack = as.integer(has_N | has_D),
           unclassified = as.integer(!(has_P | has_N | has_D)))
}
# 통합 파일의 has_*와 단위로 다시 계산한 값이 같은지 먼저 확인
chk <- recompute(u) |> inner_join(select(v, id, P0 = has_P, N0 = has_N, D0 = has_D), by = "id")
stopifnot(all(chk$has_P == chk$P0), all(chk$has_N == chk$N0), all(chk$has_D == chk$D0))

variants <- list(
  main      = v,
  d30       = v_d30,
  no_ocr    = recompute(filter(u, ocr_only == 0)),
  no_review = recompute(filter(u, review == 0))
)
sens <- bind_rows(lapply(names(variants), \(nm) rates(variants[[nm]], period, party) |> mutate(variant = nm)))
sens_long <- sens |>
  select(variant, period, party, n_videos, starts_with("pct_")) |>
  pivot_longer(starts_with("pct_"), names_to = "func", names_prefix = "pct_", values_to = "pct")
sens_tbl <- sens_long |>
  filter(variant != "main") |>
  left_join(sens_long |> filter(variant == "main") |> select(period, party, func, pct_main = pct, n_main = n_videos),
            by = c("period", "party", "func")) |>
  mutate(diff_pp = round(pct - pct_main, 1)) |>
  left_join(labels, by = "period") |>
  select(variant, period, label, party, func, n_main, n_videos, pct_main, pct, diff_pp) |>
  arrange(variant, period, party, func)
write_excel_csv(sens_tbl, file.path(OUT, "msg_sensitivity.csv"))

# 6. 그림 ---------------------------------------------------------------------
heat_long <- function(df) {
  df |>
    select(any_of(c("period", "label", "party", "party_lab", "issue", "issue_lab")), n_videos, starts_with("pct_")) |>
    pivot_longer(starts_with("pct_"), names_to = "func", names_prefix = "pct_", values_to = "pct") |>
    mutate(func = factor(FUNCS[func], levels = FUNCS))
}
heat_theme <- theme_minimal(base_family = FONT, base_size = 11) +
  theme(panel.grid = element_blank(), axis.title = element_blank(),
        legend.position = "bottom", legend.title = element_text(size = 9),
        plot.title = element_text(face = "bold", size = 12),
        plot.subtitle = element_text(size = 9, colour = "grey30"),
        plot.caption = element_text(size = 8, colour = "grey40", hjust = 0),
        strip.text = element_text(face = "bold"),
        plot.title.position = "plot", plot.caption.position = "plot")
heat_fill <- scale_fill_gradientn(colours = SEQ, limits = c(0, 100), name = "영상 비율(%)")
cell_text <- function(p) {
  p + geom_text(aes(label = sprintf("%.0f", pct), colour = pct >= 55), family = FONT, size = 3.4) +
    scale_colour_manual(values = c(`TRUE` = "white", `FALSE` = "grey15"), guide = "none")
}
CAPTION <- paste0("포함률 = 그 기능의 의미 단위가 하나 이상 있는 영상 비율. 공격 = N 또는 D.
",
                  "D는 사람 코더 간 신뢰도(α)가 기준 미달이라 탐색적 결과.\n",
                  "분류: Claude Opus 5.5 (코드북 v1.3), 테스트 80 기준 P·N·공격 F1 ≥ .80")

p1 <- pooled |>
  mutate(party = factor(sprintf("%s (n=%d)", party, n_videos),
                        levels = rev(sprintf("%s (n=%d)", pooled$party, pooled$n_videos)))) |>
  heat_long() |>
  ggplot(aes(func, party, fill = pct)) +
  geom_tile(colour = "white", linewidth = 1.5) + heat_fill + heat_theme +
  labs(title = "정당별 숏츠 메시지 기능 포함률 (선거 구간 전체)",
       subtitle = "다섯 선거의 D-60 ~ D-1 영상을 모두 합쳐 계산", caption = CAPTION)
ggsave(file.path(OUT, "fig_heatmap_party.png"), cell_text(p1), width = 8, height = 4.6, dpi = 200, device = ragg::agg_png)

pp <- party_period |>
  mutate(party_lab = sprintf("%s (n=%d)%s", party, n_videos, ifelse(small, " *", ""))) |>
  heat_long() |>
  mutate(party_lab = reorder(party_lab, -as.integer(party)))
p2 <- ggplot(pp, aes(func, party_lab, fill = pct)) +
  geom_tile(colour = "white", linewidth = 1.2) + heat_fill + heat_theme +
  facet_grid(label ~ ., scales = "free_y", space = "free_y", switch = "y") +
  theme(strip.placement = "outside", strip.text.y.left = element_text(angle = 0, face = "bold")) +
  theme(axis.text.x = element_text(size = 9)) +
  labs(title = "구간별 정당 × 메시지 기능 포함률",
       subtitle = sprintf("* 영상 %d개 미만 칸 (비율이 몇 개 영상에 크게 흔들림)", SMALL_CELL),
       caption = CAPTION)
ggsave(file.path(OUT, "fig_heatmap_party_period.png"), cell_text(p2), width = 9.5, height = 11, dpi = 200, device = ragg::agg_png)

ip <- issue_party |>
  filter(party_compare, n_videos >= MIN_ISSUE_PARTY) |>
  mutate(issue_lab = paste0(period, "구간 ", issue),
         party = factor(party, levels = PARTY_ORDER))
if (nrow(ip) > 0) {
  p3 <- ip |>
    mutate(pct = pct_attack, issue_lab = factor(issue_lab, levels = rev(unique(issue_lab)))) |>
    ggplot(aes(party, issue_lab, fill = pct)) +
    geom_tile(colour = "white", linewidth = 1.2) + heat_fill + heat_theme +
    labs(title = "이슈별 정당의 공격 메시지 포함률 (공격 = N 또는 D)",
         subtitle = sprintf("정당 비교 기준을 넘은 이슈만 (이슈 영상 %d개 이상인 정당이 %d개 이상)
빈칸 = 그 정당 이슈 영상 %d개 미만",
                            MIN_ISSUE_PARTY, MIN_ISSUE_PARTIES, MIN_ISSUE_PARTY),
         caption = paste0("이슈 문서 = 키워드 2번 이상(고유명사 이슈는 1번 이상). 여러 이슈에 걸린 영상은 이슈마다 셈.\n",
                          "영상 안에 이슈가 여럿이면 공격이 어느 이슈를 향한 것인지는 구분하지 못함.
",
                          "이슈 범위: ", issue_scope))
  ggsave(file.path(OUT, "fig_heatmap_issue_attack.png"), cell_text(p3),
         width = 8, height = 2 + 0.38 * n_distinct(ip$issue_lab), dpi = 200, device = ragg::agg_png)
}

# 7. 요약 md -------------------------------------------------------------------
md_tbl <- function(df) {
  df <- mutate(df, across(everything(), as.character))
  c(paste0("| ", paste(names(df), collapse = " | "), " |"),
    paste0("|", strrep("---|", ncol(df))),
    apply(df, 1, \(r) paste0("| ", paste(r, collapse = " | "), " |")))
}
fmt <- function(df) df |> transmute(party, n = n_videos, `P%` = pct_P, `N%` = pct_N, `D%(탐색)` = pct_D,
                                     `공격%` = pct_attack, `미분류%` = pct_unclassified)
max_sens <- sens_tbl |> filter(func != "D") |> group_by(variant) |>
  summarise(max_abs_pp = max(abs(diff_pp)), .groups = "drop")
max_sens_big <- sens_tbl |> filter(func != "D", n_main >= SMALL_CELL) |> group_by(variant) |>
  summarise(max_abs_pp_big = max(abs(diff_pp)), .groups = "drop")

summary_md <- c(
  "# 메시지 기능 집계 요약 (자동 생성)", "",
  sprintf("- 만든 때: %s, `R/13_message_function.R`", format(Sys.time(), "%Y-%m-%d %H:%M")),
  sprintf("- 영상 %d개 (status ok %d, 결측 %d). 분모는 ok 영상", nrow(v_all), nrow(v), n_missing),
  "- 주 지표: 영상 유형 포함률. **D는 탐색적**(사람 코더 간 α 미달). 참고 지표(의미 단위 구성비)는 `msg_unit_share.csv`",
  sprintf("- 이슈 범위: %s", issue_scope), "",
  "## 정당별 전체 기간 (pooled: 영상을 모두 합쳐 계산)", "", md_tbl(fmt(pooled)), "",
  "## 정당별 전체 기간 (period_mean: 구간별 비율의 단순 평균)", "",
  md_tbl(fmt(period_mean) |> mutate(n = paste0(n, " (", period_mean$n_periods, "개 구간)"))), "",
  "## 구간 × 정당", "",
  md_tbl(party_period |> transmute(구간 = period, party, n = paste0(n_videos, ifelse(small, " *", "")),
                                   `P%` = pct_P, `N%` = pct_N, `D%(탐색)` = pct_D, `공격%` = pct_attack,
                                   `미분류%` = pct_unclassified)),
  "", sprintf("\\* 영상 %d개 미만", SMALL_CELL), "",
  "## 정당 비교 이슈의 정당별 포함률", "",
  md_tbl(issue_party |> filter(party_compare) |>
           transmute(구간 = period, issue, party, n = paste0(n_videos, ifelse(small, " *", "")),
                     `이슈 내 몫%` = issue_owner_share, `P%` = pct_P, `N%` = pct_N, `D%(탐색)` = pct_D,
                     `공격%` = pct_attack)),
  "", sprintf("\\* 그 정당 이슈 영상 %d개 미만 (비교에서 해석하지 않음)", MIN_ISSUE_PARTY), "",
  "## 민감도 분석: 주 결과와의 최대 차이 (%p, D 제외)", "",
  md_tbl(left_join(max_sens, max_sens_big, by = "variant") |>
           rename(`모든 칸` = max_abs_pp, `영상 30개 이상 칸` = max_abs_pp_big)),
  "", "칸별 차이는 `msg_sensitivity.csv`. d30 = D-30부터, no_ocr = OCR에서만 나온 단위 제외, no_review = review 1 단위 제외", "",
  "## 의미 단위 구성비 (정당별 전체 기간, 참고 지표)", "",
  "P·N·D 의미 단위 수 / 전체 단위 수. 단위 분할 자체는 테스트 80에서 검증하지 않았음(영상 단위 포함 여부만 검증). 단위가 많은 영상의 무게가 큼", "",
  md_tbl(unit_overall |> transmute(method, party, n_units, `단위/영상` = units_per_video,
                                   `P%` = share_P, `N%` = share_N, `D%(탐색)` = share_D))
)
writeLines(summary_md, file.path(OUT, "msg_summary.md"), useBytes = TRUE)

cat("saved:", paste(list.files(OUT), collapse = ", "), "\n")
print(as.data.frame(fmt(pooled)))
