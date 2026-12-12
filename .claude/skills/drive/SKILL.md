---
name: drive
description: 최신 분석 결과(코퍼스·토큰·사전·EDA 출력)를 팀 공유 드라이브에 올린다. 같은 이름의 이전 파일은 '_이전 버전' 폴더로 옮긴다. 사용자가 /drive 라고 입력할 때만 쓴다.
disable-model-invocation: true
argument-hint: "[올릴 파일 경로들 (선택, 없으면 이번 대화에서 바뀐 결과물)]"
---

# /drive — 팀 드라이브 업로드

Google Drive 커넥터(`search_files`, `create_file`, `update_file`)를 쓴다. 도구가 지연 로드 상태면 ToolSearch로 한 번에 불러온다.

## 폴더 (팀 폴더 `1LTtb689aOHCEStwO_DAHnIfRaXDjUvDT` 아래)

| 로컬 파일 | 드라이브 폴더 | 폴더 id |
|---|---|---|
| `data/analysis_corpus.csv` (zip으로), `dict/asr_corrections*.csv`, `dict/ocr_corrections*.csv` | 02_데이터 전처리/분석용 코퍼스 | `1khYEH7kiPORLjgTC-9DlRxAGr-KCPPEK` |
| `data/tokens_nouns.csv` (zip으로), `R/05_tokenize.R`, `R/stopwords.R`, `dict/token_fixes.csv`, `dict/user_dict_added.csv`, `dict/josa_stripped.csv`, `dict/stopwords.csv`, `output/tokens/token_top300.csv` | 02_데이터 전처리/명사 토큰 | `1ja_JNTcEJbLshHXO2q05Nvdwls00Q8ce` |
| 생산량 시계열 (`output/volume/` (`fig_volume_*`, `volume_*.csv`), `scripts/plot_volume_by_party.py`) | 03_EDA/생산량 시계열 | `14-cu7O62aKwP3kMZ0E8sGZSJq21-Viqd` |
| 구간 관련 (`R/02~04`, `data/periods.csv`, `output/volume/surge_*`, `sensitivity_*`) | 03_EDA/구간 설정 | `1yl5vDhfN1Zgc0PUWGlFW233BlFO_2rjS` |
| 단어 빈도 (`R/06_*.R`, `output/tokens/top100_by_period*`, `token_top100_filtered.csv`, 워드클라우드) | 03_EDA/단어 빈도 | `1HwpzSCihHdPVzNOmno2xx_kbTby7wn7e` |
| 이슈 후보 (`R/07_*.R`, `R/08_*.R`, `output/tfidf_lda/` (`tfidf_by_period*`, `lda_*`), `output/issue/issue_candidates.md`, `dict/lda_generic.csv`) | 03_EDA/이슈 후보 (TF-IDF·LDA) | `1qeUAqEV5vvKpKHtbLqXAV73zeTcYzWZW` |
| 정당별 이슈 (`R/11_*.R`, `output/issue/party_issue_share*`, `output/tfidf_lda/party_*`, `output/issue/issues_by_party.md`) | 03_EDA/정당별 이슈 | `1_pDMDi1ldqPKt3HA0rwMsWJ3CUZIQv0Y` |
| 위에 맞지 않는 `output/` 결과, `R/09_*.R` 이후 스크립트 | 03_EDA 바로 아래 (주제가 생기면 하위 폴더를 만들고 이 표에 추가) | `1kPwwIJprhznHws_M07kHHsPh1cWLQ7Bz` |
| 교체된 이전 파일 | 02_데이터 전처리/_이전 버전 (2026-12-04 교체) | `16Rc37c9kIBuN7tUhr6Fgb3u6tDeDnLWY` |

표에 없는 새 종류의 파일은 어디에 둘지 사용자에게 묻는다.

## 절차

1. 올릴 파일을 정한다: `$ARGUMENTS`가 있으면 그것, 없으면 이번 대화에서 바뀌었거나 새로 만든 결과물. 목록을 사용자에게 한 줄로 보여 준다.
2. **커밋된 내용을 올린다.** 다른 세션이 작업 중일 수 있으므로, 커밋 안 된 변경이 있는 파일은 `git show HEAD:<경로>`로 커밋 버전을 스크래치패드에 꺼내 올리고, 그렇게 했다고 알린다.
3. 큰 CSV(`analysis_corpus.csv`, `tokens_nouns.csv`)는 스크래치패드에서 같은 이름의 zip으로 묶는다 (Python `zipfile`, ZIP_DEFLATED).
4. 대상 폴더에서 `parentId = '<id>'`로 같은 이름 파일을 찾고, 있으면 `update_file`의 `parentId`로 `_이전 버전` 폴더로 옮긴다 (삭제하지 않음).
5. 업로드: `create_file`에 `base64Content = "sha256:<해시>:<절대경로, / 구분>"` 파일 참조, `disableConversionToGoogleType: true`, `contentMimeType`(csv `text/csv`, R `text/plain`, zip `application/zip`, png `image/png`). 해시는 업로드 직전에 `sha256sum`으로 계산한다. 해시 불일치 오류가 나면 그 사이 파일이 바뀐 것이므로 2번 방식으로 커밋 버전을 올린다.
6. 올린 파일·폴더와 옮긴 이전 파일을 표로 보고한다.
