# 주요 정당의 유튜브 숏츠 활용 전략 분석 — 재현 안내

빅데이터와 정치 기말 팀프로젝트 (8조). 연구 질문: **정당들은 숏츠에서 어떠한 정치적 메시지를 얼마나 생산하는가?**

- 연구 설계·결정 기록: `CLAUDE.md` 3·4장, 진행 상황·버전·처리 기준: `CONTEXT.md`
- 메시지 분류 방법: `방법론_LLM_메시지분류.md`, 코드북: `코드북_v1.3.md`(동결판)

## 1. 재현에 필요한 환경

| 구분 | 버전 |
|---|---|
| R | 4.6.2 (패키지 버전은 `CONTEXT.md` 4장) |
| 형태소 분석 | KoNLP 0.80.2 + Sejong 사전, rJava, OpenJDK 11 |
| Python | 3.12 (`pandas`, `openpyxl`, `numpy`. 받아쓰기·OCR·LLM 분류를 다시 할 때만 `faster-whisper 1.2.1`·`av<16`·`yt-dlp`·`paddleocr 3.8.0`·`anthropic`) |

모든 스크립트는 **이 폴더(최상단)를 작업 디렉터리로** 두고 실행한다. 경로는 상대경로다.

## 2. 이미 들어 있는 중간 자료 (다시 수집하지 않아도 됨)

수집·받아쓰기·OCR은 유튜브 접속과 긴 계산 시간이 필요하므로 결과 파일을 함께 둔다.

| 파일 | 내용 | 만든 스크립트 |
|---|---|---|
| `data/shorts_all.csv` | 12개 채널 숏츠 목록 10,702개 | `scripts/collect_inventory.py` → `merge_inventory.py` (YouTube API 키 필요) |
| `data/transcripts/transcripts_all.csv` | Whisper 받아쓰기 8,074개 | `scripts/transcribe_shorts.py` → `merge_transcripts.py` |
| `data/ocr/ocr_text_all.csv` | 음성 없는·짧은 영상 화면 글자 OCR 421개 | `scripts/ocr_shorts.py` |
| `data/analysis_corpus.csv` | 분석용 코퍼스 (제목 + 교정 자막 + OCR) | `R/01_build_corpus.R` |
| `data/tokens_nouns.csv` | 명사 토큰 | `R/05_tokenize.R` |

## 3. 분석 재현 순서

```
Rscript R/01_build_corpus.R        # 코퍼스 (교정표 dict/ 적용)
Rscript R/02_volume_periods.R      # 생산량 시계열
Rscript R/05_tokenize.R            # 명사 토큰 (약 2.5분)
Rscript R/06_top_words_by_period.R
Rscript R/07_tfidf_by_period.R
Rscript R/08_lda_by_period.R       # seed 2026, 약 2분
Rscript R/10_issue_doc_counts.R
Rscript R/11_issues_by_party.R     # R/10 다음에 실행
Rscript R/12_coding_sample.R       # 평가 표본 (seed 2026×100+구간)
python -I scripts/compare_pilot.py --set pilot   # 시험 1회차 코더 간 일치도
python -I scripts/compare_pilot.py --set test    # 테스트 80 코더 간 일치도
python -I scripts/bootstrap_test80_ci.py         # α 부트스트랩 95% CI (seed 2026)
python -I scripts/evaluate_llm_test80.py --tag test80   # LLM–정답지 평가 (LLM 결과가 있을 때)
```

구간 정의는 `data/periods.csv` (R에서는 `source("R/periods.R")`), 결과는 `output/`에 저장된다.

## 4. 사람 코딩·LLM 분류 자료

- 시험 1회차 코딩: `data/coding/round1/`, 테스트 80 코딩: `data/coding/test80/`, 조정(정답지): `output/test80/test80_adjudication_AI입력금지.xlsx`
  - 파일 이름의 `_AI입력금지`는 팀 내부 규칙(정답지 확정 전 생성형 AI에 넣지 않음) 표시다. 재현에는 그대로 쓴다.
- LLM 프롬프트: `prompts/llm_classify_v1.md`, 실행: `scripts/llm_classify.py`, 실행 환경: `LLM_실행환경.md`
- 생성형 AI 사용 기록: `CONTEXT.md` 8장(작업 로그)
