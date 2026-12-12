# LLM 분류 대기열 (여러 계정 분담)

- 만든 때: 2026-12-07 19:33, 시드 2026, 묶음 크기 250
- 선거 구간 영상 3,520개 중 이미 분류 508개 제외 → 대기열 3,012개, 묶음 13개
- 뺀 기준 파일: raw_period1.jsonl, raw_period2.jsonl, raw_period3.jsonl
- queue_sha 03dc445a5f60, done_sha da3d89288e41
- prompt_sha abf4d100 (모든 계정 같은 모델·effort·프롬프트)

## 대기열의 구간 × 정당

| 구간 | 개혁신당 | 국민의힘 | 더불어민주당 | 정의당 | 조국혁신당 |
|---|---|---|---|---|---|
| 1 | 0 | 178 | 324 | 55 | 0 |
| 4 | 552 | 494 | 494 | 66 | 91 |
| 5 | 55 | 312 | 65 | 155 | 171 |

## 실행

계정마다 block_log.csv에서 아직 비어 있는 다음 묶음을 골라 이름을 적고 돌린다.

```
python -I scripts/llm_classify.py run --backend cli --set ids --ids data/llm_blocks/block_01.csv --allow-test --tag q01 --config-dir <그 계정의 설정 폴더>
```

- 같은 묶음을 두 계정이 돌리지 않는다. 멈추면 같은 계정·같은 명령으로 이어서 돈다
- 테스트 80 영상도 대기열에 들어 있다(전체 분류는 평가가 끝난 뒤라 --allow-test)
- 끝나면 block_log.csv에 끝난 시각과 ok·check_fail 수를 적는다
