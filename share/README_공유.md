# 메시지 분류 공유 묶음 (2026-12-05)

이 묶음만으로 팀이 정한 메시지 분류 설계를 이해하고, 평가 표본과 코딩 문서를 똑같이 다시 만들 수 있다.
AI에 넣을 때는 이 README → `CLAUDE.md` → `방법론_LLM_메시지분류.md` → `코드북_v1_초안.md` 순서로 읽게 한다.

## 읽는 문서
| 파일 | 내용 |
|---|---|
| `CLAUDE.md` | 연구설계와 팀 결정 기록. 3장 = 확정 설계, 4장 = 결정 이력(날짜순, 나중 결정이 앞선 결정을 바꿈) |
| `방법론_LLM_메시지분류.md` | LLM 메시지 분류 절차, 표본, 신뢰도 기준 수치, 남은 결정(10장) |
| `코드북_v1_초안.md` | 사람 코더와 LLM이 함께 쓰는 코드북. 예시·경계 사례 규칙은 시험 코딩 뒤 채움 |

예전 자료(아원 코딩북 v0.7, 아원 LLM 패키지·인계서, 30+30 검수)는 다른 데이터로 만든 것이라 **이 연구에서 참조하지 않으며 묶음에 없다.**

## 데이터와 코드
| 파일 | 내용 |
|---|---|
| `data/analysis_corpus.csv` | 분석용 코퍼스 8,074개. 분류 입력은 `title`, `text`(교정 자막), `ocr_text`(화면 글자, 일부 영상만) |
| `data/periods.csv`, `R/periods.R` | 5개 구간(선거일 D-60 ~ D-1)과 `assign_period()`, `in_sample()` |
| `R/12_coding_sample.R` | 평가 표본 275 추출 (구간별, seed = 2026×100 + 구간). 결과가 아래 csv와 같아야 함 |
| `data/dev_ids.csv` | 코드북·프롬프트 개발에 쓴 영상 ID. 표본과 겹치면 예비 영상으로 교체 |
| `data/coding_sample_276.csv`, `data/coding_sample_reserve.csv` | 확정 표본(시험 59 + 본 216)과 예비 영상 |
| `scripts/make_coding_docs.py` | 코더별 코딩 문서(HTML → 구글 문서) 생성 |
| `scripts/make_coding_sheets.py` | 코더별 코딩 시트(xlsx) 생성 (출처 열이 남아 있는 예전 형식) |
| `data/coding/` | 생성된 시험 코딩 문서·시트 |

## 다시 만들기
작업 폴더를 이 묶음의 최상위로 두고 실행한다.
```
Rscript R/12_coding_sample.R                     # readr, dplyr, tidyr 필요. 표본 275 재생성
python scripts/make_coding_docs.py --set pilot   # 표준 라이브러리만 사용
python scripts/make_coding_sheets.py --set pilot # openpyxl 필요
```

## 아직 없는 것
- LLM 프롬프트와 실행 코드: 코드북 v1.0(시험 코딩 뒤)이 나와야 쓴다. 형식은 방법론 5장.
- 지표(의미 단위 구성비 / 영상 유형 포함률) 결정: 방법론 10장.
