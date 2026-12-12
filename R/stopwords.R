# 불용어 사전 불러오기와 토큰 필터
#   사용: source("R/stopwords.R"); tokens <- filter_tokens(read_csv("data/tokens_nouns.csv"))
#   사전: dict/stopwords.csv (word, category, reason). 단어를 추가·삭제할 때는 사유도 적는다.
#   필터: 1글자 토큰, 숫자만 있는 토큰, 불용어 제외

library(readr)
library(dplyr)
library(stringr)

stop_words <- read_csv("dict/stopwords.csv", show_col_types = FALSE)$word

filter_tokens <- function(tokens, min_chars = 2) {
  tokens |>
    filter(nchar(word) >= min_chars,
           !str_detect(word, "^[0-9.,]+$"),
           !word %in% stop_words)
}
