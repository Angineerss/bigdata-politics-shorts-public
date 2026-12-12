# 01_build_corpus.R
# 받아쓰기 결과에 메타데이터를 붙이고, 제외 기준·고유명사 교정을 적용해 분석용 코퍼스를 만든다.
# 실행: 팀프로젝트 폴더에서  Rscript R/01_build_corpus.R
#
# 입력
#   data/transcripts/transcripts_all.csv  받아쓰기 결과 (영상 1개 = 1줄)
#   data/shorts_all.csv          마스터 목록 (조회수·설명 등 메타데이터)
#   data/repetition_flags.csv    Whisper 반복 출력 의심 영상 (scripts/check_repetition.py)
#   dict/asr_corrections.csv     고유명사 오인식 교정표 (wrong -> right)
#   data/ocr/ocr_text_all.csv     자막 부족 영상 420개의 화면 글자 OCR (scripts/ocr_shorts.py, PaddleOCR)
#   dict/ocr_corrections.csv     OCR 전용 오인식 교정표 (asr 교정표와 함께 OCR 텍스트에 적용)
# 출력
#   data/analysis_corpus.csv     분석용 코퍼스. doc = 제목 + 교정된 자막 (+ 자막 부족 시 화면 글자 OCR)
#   data/exclusion_log.csv       제외·처리 규칙별 정당 단위 건수 (보고서용)

suppressPackageStartupMessages({
  library(dplyr); library(readr); library(stringr); library(tidyr)
})

START_DATE <- as.Date("2021-07-01")  # 이전 날짜는 예전 영상이 쇼츠로 분류된 것
MIN_CHARS  <- 20                     # 공백 제외 자막 글자 수가 이보다 적으면 '자막 부족'
OCR_MIN    <- 30                     # 공백·구분자 제외 OCR 글자 수가 이보다 적으면 OCR을 쓰지 않음

tr  <- read_csv("data/transcripts/transcripts_all.csv", col_types = cols(id = "c", .default = "c"))
ms  <- read_csv("data/shorts_all.csv",      col_types = cols(id = "c", .default = "c"))
rep <- read_csv("data/repetition_flags.csv", col_types = cols(id = "c", .default = "c"))
fix <- read_csv("dict/asr_corrections.csv",  col_types = "ccc")
ocr <- read_csv("data/ocr/ocr_text_all.csv", col_types = cols(id = "c", .default = "c"))
ocr_fix <- read_csv("dict/ocr_corrections.csv", col_types = "ccc")

# 0. 유니코드 정규화 (2026-12-08) --------------------------------------------
# 일부 제목·설명이 한글 자모 분리형(NFD, 주로 이준석·국민의힘TV)으로 수집됐다. 그대로 두면
# 형태소 분석에서 낱말이 빠지고 이슈 키워드 정규식에도 걸리지 않는다. 모든 글자 열을 완성형(NFC)으로 맞춘다.
to_nfc <- function(df) mutate(df, across(where(is.character), stringi::stri_trans_nfc))
n_nfd_titles <- sum(!stringi::stri_trans_nfc(coalesce(tr$title, "")) == coalesce(tr$title, ""))
tr <- to_nfc(tr); ms <- to_nfc(ms); ocr <- to_nfc(ocr)
cat("NFD 제목을 NFC로 바꾼 영상:", n_nfd_titles, "개\n")

# 1. 메타데이터 결합 ---------------------------------------------------------
meta <- ms |>
  select(id, channel_id, posted_kst, view_count, like_count, comment_count,
         description, tags)
d <- tr |>
  select(id, party, actor_name, actor_type, date, title, duration, text, status,
         speech_sec, avg_logprob, no_speech_prob, transcribed_by) |>
  left_join(meta, by = "id") |>
  mutate(date = as.Date(date),
         across(c(duration, speech_sec, avg_logprob, no_speech_prob,
                  view_count, like_count, comment_count), as.numeric))
stopifnot(!anyDuplicated(d$id), all(!is.na(d$channel_id)))

# 2. 고유명사 교정 -----------------------------------------------------------
d$text_raw <- d$text
d$text <- coalesce(d$text, "")
fix_counts <- integer(nrow(fix))
for (i in seq_len(nrow(fix))) {
  fix_counts[i] <- sum(str_count(d$text, fixed(fix$wrong[i])))
  d$text <- str_replace_all(d$text, fixed(fix$wrong[i]), fix$right[i])
}
fix$n_replaced <- fix_counts
d$n_fixed <- rowSums(sapply(fix$wrong, \(w) str_count(coalesce(d$text_raw, ""), fixed(w))))

# 2b. 화면 글자(OCR) 결합·교정 -----------------------------------------------
# 음성 없음·자막 짧은 영상은 화면 자막에 메시지가 담긴 경우가 많아 OCR로 추출했다.
# ocr_text는 줄을 " / "로 이은 것 (여러 프레임에 계속 나온 제목 자막은 앞에 1번만).
stopifnot(!anyDuplicated(ocr$id), all(ocr$id %in% d$id))
d <- d |> left_join(select(ocr, id, ocr_text_raw = ocr_text), by = "id")
all_fix <- bind_rows(fix |> select(wrong, right) |> mutate(table = "asr"),
                     ocr_fix |> select(wrong, right) |> mutate(table = "ocr"))
d$ocr_text <- coalesce(d$ocr_text_raw, "")
ocr_fix_counts <- integer(nrow(all_fix))
for (i in seq_len(nrow(all_fix))) {
  ocr_fix_counts[i] <- sum(str_count(d$ocr_text, fixed(all_fix$wrong[i])))
  d$ocr_text <- str_replace_all(d$ocr_text, fixed(all_fix$wrong[i]), all_fix$right[i])
}
all_fix$n_replaced_ocr <- ocr_fix_counts
d$n_fixed_ocr <- rowSums(sapply(all_fix$wrong, \(w) str_count(coalesce(d$ocr_text_raw, ""), fixed(w))))
d$ocr_chars <- str_length(str_remove_all(d$ocr_text, "\\s|/"))

# 3. 반복 출력 정리 -----------------------------------------------------------
# 1~3어절 덩어리가 3번 이상 연달아 나오면 1번만 남긴다 ("남 남 남 ..." -> "남")
collapse_rep <- function(x) str_replace_all(
  x, regex("(\\S+(?:\\s+\\S+){0,2}?)(?:\\s+\\1){2,}"), "\\1")
before <- d$text
d$text <- collapse_rep(d$text)
d$rep_collapsed <- d$text != before
d$rep_flag <- d$id %in% rep$id

# 4. 제외·자막 부족 판정 ----------------------------------------------------
d <- d |>
  mutate(
    n_chars = str_length(str_remove_all(text, "\\s")),
    exclude_reason = case_when(
      date < START_DATE ~ "2021-07 이전 영상",
      TRUE ~ NA_character_),
    text_status = case_when(
      status == "no_speech"   ~ "음성 없음",
      n_chars < MIN_CHARS     ~ "자막 짧음",
      TRUE                    ~ "정상"),
    # 자막이 부족하면 화면 글자(OCR)를 붙인다. OCR도 30자 미만이면 제목만 쓴다
    doc_source = case_when(
      text_status == "정상"                          ~ "제목+자막",
      ocr_chars < OCR_MIN                            ~ "제목만",
      text_status == "음성 없음"                     ~ "제목+OCR",
      text_status == "자막 짧음"                     ~ "제목+자막+OCR"),
    title_clean = title |>
      str_remove_all(regex("#(shorts|쇼츠|숏츠)\\b", ignore_case = TRUE)) |>
      str_replace_all("#", " ") |> str_squish(),
    ocr_doc = str_replace_all(ocr_text, " / ", " "),
    doc = case_when(
      doc_source == "제목+자막"     ~ paste(title_clean, text),
      doc_source == "제목+OCR"      ~ paste(title_clean, ocr_doc),
      doc_source == "제목+자막+OCR" ~ paste(title_clean, text, ocr_doc),
      TRUE                          ~ title_clean) |> str_squish()
  )

# 5. 저장 --------------------------------------------------------------------
out <- d |>
  filter(is.na(exclude_reason)) |>
  select(id, party, actor_name, actor_type, channel_id, date, posted_kst,
         duration, view_count, like_count, comment_count,
         title, description, tags, text_raw, text, ocr_text_raw, ocr_text, doc,
         doc_source, text_status, n_chars, ocr_chars, rep_flag, rep_collapsed, status, speech_sec, avg_logprob,
         no_speech_prob, transcribed_by) |>
  arrange(date, party, id)
write_excel_csv(out, "data/analysis_corpus.csv", na = "")

# 자막 부족 영상(음성 없음 + 자막 짧음)만 따로 저장. scripts/ocr_shorts.py의 입력 목록
special <- out |>
  filter(text_status != "정상") |>
  select(id, party, actor_name, actor_type, date, duration, view_count,
         text_status, n_chars, title, description, text_raw, status, speech_sec) |>
  arrange(text_status, party, date)
write_excel_csv(special, "data/special_cases.csv", na = "")

log_tbl <- bind_rows(
  d |> count(party, name = "n") |> mutate(rule = "0. 받아쓰기 전체"),
  d |> filter(!is.na(exclude_reason)) |> count(party, name = "n") |>
    mutate(rule = "1. 제외: 2021-07 이전 영상"),
  d |> filter(rep_flag) |> count(party, name = "n") |>
    mutate(rule = "2. 처리: 반복 출력 의심 (반복 구간을 1회로 줄임)"),
  d |> filter(rep_collapsed, !rep_flag) |> count(party, name = "n") |>
    mutate(rule = "2b. 처리: 그 외 반복 구간을 줄인 영상"),
  d |> filter(text_status == "음성 없음") |> count(party, name = "n") |>
    mutate(rule = "3. 자막 부족: 음성 없음 (BGM 등)"),
  d |> filter(doc_source == "제목+OCR") |> count(party, name = "n") |>
    mutate(rule = "3a. 제목+화면 글자(OCR): 음성 없음"),
  d |> filter(text_status == "자막 짧음") |> count(party, name = "n") |>
    mutate(rule = sprintf("4. 자막 부족: 자막 %d자 미만", MIN_CHARS)),
  d |> filter(doc_source == "제목+자막+OCR") |> count(party, name = "n") |>
    mutate(rule = "4a. 제목+자막+화면 글자(OCR): 자막 짧음"),
  d |> filter(doc_source == "제목만") |> count(party, name = "n") |>
    mutate(rule = sprintf("4b. 제목만 사용: 자막 부족이면서 OCR %d자 미만", OCR_MIN)),
  d |> filter(n_fixed > 0) |> count(party, name = "n") |>
    mutate(rule = "5. 처리: 고유명사 교정이 1건 이상 적용된 영상"),
  d |> filter(n_fixed_ocr > 0) |> count(party, name = "n") |>
    mutate(rule = "5b. 처리: OCR 텍스트에 교정이 1건 이상 적용된 영상"),
  out |> count(party, name = "n") |> mutate(rule = "9. 분석 코퍼스")
) |>
  pivot_wider(names_from = party, values_from = n, values_fill = 0) |>
  mutate(합계 = rowSums(across(where(is.numeric)))) |>
  arrange(rule)
write_excel_csv(log_tbl, "data/exclusion_log.csv")
write_excel_csv(fix, "dict/asr_corrections_applied.csv")
write_excel_csv(filter(all_fix, n_replaced_ocr > 0), "dict/ocr_corrections_applied.csv")

cat("\n정당별 doc_source 비율(%):\n")
print(as.data.frame(out |> count(party, doc_source) |>
  group_by(party) |> mutate(pct = round(100 * n / sum(n), 1)) |>
  select(-n) |> pivot_wider(names_from = doc_source, values_from = pct, values_fill = 0)))

cat("분석 코퍼스:", nrow(out), "개\n")
print(as.data.frame(log_tbl))
cat("\n교정 적용 건수 상위:\n")
print(as.data.frame(head(arrange(fix, desc(n_replaced)), 15)))
