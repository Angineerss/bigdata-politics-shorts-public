# 05_tokenize.R
# 분석 코퍼스 전체(data/analysis_corpus.csv)의 명사 토큰을 만든다. 이후 TF-IDF·LDA는 모두 이 파일을 쓴다.
#
# 절차
#   1. 사전: KoNLP 세종 사전 + dict/user_dict.csv(정당명·인물명) + dict/user_dict_added.csv(토큰 검토 후 추가)
#   2. 문장 정리: '#' 기호만 지우고 해시태그 단어는 남김. 한글·영문·숫자 외 문자는 공백
#   3. KoNLP::extractNoun()으로 문서마다 명사 추출
#   4. 후처리
#      a. 토큰 교정표 dict/token_fixes.csv (from → to, to가 비어 있으면 토큰 삭제)
#      b. 끝에 조사가 붙은 토큰은 앞부분(2글자 이상)이 '독립 단어'일 때만 조사를 뗌
#         독립 단어 = 사용자 사전 단어 또는 1차 추출에서 그 형태 그대로 5번 이상 나온 토큰
#         뗀 기록은 dict/josa_stripped.csv (형태별 건수)
#      c. 조사를 뗀 결과에 토큰 교정표를 한 번 더 적용 (표기 통일: 헌재→헌법재판소, 더불어민주당→민주당, 국힘→국민의힘)
#   ※ 불용어·글자 수 필터는 여기서 하지 않음 (분석 스크립트에서 R/stopwords.R로 적용)
# 출력
#   data/tokens_nouns.csv     id, word (문서 내 등장 순서, 중복 포함)
#   output/tokens/token_top300.csv   빈도 상위 300개 (검토용)

suppressPackageStartupMessages({
  library(dplyr); library(readr); library(stringr); library(tidyr); library(KoNLP)
})

corpus <- read_csv("data/analysis_corpus.csv", col_types = cols(.default = "c"), progress = FALSE)

# 1. 사전 ---------------------------------------------------------------
ud <- read_csv("dict/user_dict.csv", col_types = cols(.default = "c"), progress = FALSE)
added_path <- "dict/user_dict_added.csv"
added <- if (file.exists(added_path)) read_csv(added_path, col_types = cols(.default = "c"), progress = FALSE) else
  tibble(term = character(), tag = character(), reason = character())
user_terms <- bind_rows(ud |> select(term, tag), added |> select(term, tag)) |> distinct(term, .keep_all = TRUE)
invisible(capture.output(suppressMessages(
  buildDictionary(ext_dic = "sejong", user_dic = as.data.frame(user_terms), replace_usr_dic = TRUE))))
message("사용자 사전 ", nrow(user_terms), "개 (기본 ", nrow(ud), " + 추가 ", nrow(added), ")")

# 2~3. 정리·추출 ---------------------------------------------------------
clean <- function(x) x |>
  str_replace_all("#", " ") |>
  str_replace_all("(?i)shorts", " ") |>
  str_replace_all("[^가-힣A-Za-z0-9 ]", " ") |>
  str_squish()
docs <- clean(coalesce(corpus$doc, ""))

t0 <- Sys.time()
nouns <- lapply(seq_along(docs), function(i) {
  if (i %% 1000 == 0) message(i, "/", length(docs), "  ", round(difftime(Sys.time(), t0, units = "mins"), 1), "분")
  if (!nzchar(docs[i])) return(character())
  tryCatch(unlist(extractNoun(docs[i])), error = function(e) character())
})
tokens <- tibble(id = rep(corpus$id, lengths(nouns)), word = unlist(nouns)) |>
  mutate(word = str_squish(word)) |>
  filter(nzchar(word))

# 4a. 토큰 교정 -----------------------------------------------------------
fix_path <- "dict/token_fixes.csv"
fixes <- if (file.exists(fix_path)) read_csv(fix_path, col_types = cols(.default = "c"), progress = FALSE) else
  tibble(from = character(), to = character())
apply_fixes <- function(tokens) tokens |>
  left_join(fixes |> select(from, to), by = c("word" = "from")) |>
  mutate(word = if_else(is.na(to) & !word %in% fixes$from, word, coalesce(to, ""))) |>
  select(-to) |>
  filter(nzchar(word))
tokens <- apply_fixes(tokens)

# 용언 어미로 끝나는 조각 삭제 (예: 있습니, 생각합니, 주십시, 뭡니까, 부탁드립니, 것입니)
verb_re <- "(습니|합니|십시|니까|예요|에요|입니|드립니)$"
message("용언 조각 삭제 ", sum(str_detect(tokens$word, verb_re)), "개")
tokens <- tokens |> filter(!str_detect(word, verb_re))

# 4b. 조사 떼기 -----------------------------------------------------------
josa <- c("에서는", "으로는", "에게는", "까지", "부터", "에게", "한테", "에서", "으로", "이랑",
          "께서", "은", "는", "이", "가", "을", "를", "의", "에", "로", "와", "과", "도", "만", "랑")
josa_re <- paste0("^(.{2,}?)(", paste(josa, collapse = "|"), ")$")
freq <- count(tokens, word)
standalone <- union(user_terms$term, freq$word[freq$n >= 5])

m <- str_match(tokens$word, josa_re)
strip <- !is.na(m[, 2]) & m[, 2] %in% standalone & !tokens$word %in% user_terms$term
stripped_log <- tibble(from = tokens$word[strip], to = m[strip, 2]) |> count(from, to, sort = TRUE)
write_excel_csv(stripped_log, "dict/josa_stripped.csv")
tokens$word[strip] <- m[strip, 2]
message("조사 뗀 토큰 ", sum(strip), "개 (", nrow(stripped_log), "개 형태)")

# 4c. 조사를 뗀 뒤 생긴 형태에도 교정표를 한 번 더 적용 (예: 더불어민주당의 → 더불어민주당 → 민주당)
tokens <- apply_fixes(tokens)

# 출력 ------------------------------------------------------------------
write_excel_csv(tokens, "data/tokens_nouns.csv")
top <- tokens |> filter(nchar(word) >= 2) |> count(word, sort = TRUE) |> slice_head(n = 300)
write_excel_csv(top, "output/tokens/token_top300.csv")
message("문서 ", n_distinct(tokens$id), " / ", nrow(corpus), ", 토큰 ", nrow(tokens),
        ", 걸린 시간 ", round(difftime(Sys.time(), t0, units = "mins"), 1), "분")
