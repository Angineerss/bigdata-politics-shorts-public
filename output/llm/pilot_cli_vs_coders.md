# LLM(pilot_cli) vs 시험 1회차 코더 (진단용)

`scripts/compare_llm_pilot.py`로 생성. 시험 1회차는 v1.3 동결 전 코딩이고 프롬프트 개발 자료라 **보고용 성능이 아니다**.

## 1. 영상 단위 (n = 30)

| 라벨 | 원석–아원 κ | LLM–원석 κ | LLM–아원 κ | 두 코더 같은 영상 중 LLM 일치 | 원석 / 아원 / LLM '있음' |
|---|---|---|---|---|---|
| has_P | 0.71 (0.90) | 0.44 (0.87) | 0.38 (0.83) | 0.89 (27개) | 0.80 / 0.77 / 0.93 |
| has_N | 0.83 (0.93) | 0.84 (0.93) | 0.84 (0.93) | 0.96 (28개) | 0.27 / 0.27 / 0.33 |
| has_D | 0.42 (0.87) | 0.42 (0.87) | 1.00 (1.00) | 1.00 (26개) | 0.13 / 0.13 / 0.13 |
| has_attack | 0.65 (0.83) | 0.65 (0.83) | 0.86 (0.93) | 0.96 (25개) | 0.37 / 0.40 / 0.40 |
| unclassified | 1.00 (1.00) | 0.00 (0.97) | 0.00 (0.97) | 0.97 (30개) | 0.03 / 0.03 / 0.00 |

괄호 = 일치율. κ가 nan이면 한쪽이 모두 같은 값.

## 2. 의미 단위

- 단위 수: 원석 70, 아원 116, LLM 99
- LLM–원석: 짝 48 (같은 코드 41, 다름 7), LLM만 51, 원석만 22. 코드가 다른 짝(코더→LLM): D→N 1, D→P 2, N→D 1, N→P 2, P→N 1
- LLM–아원: 짝 64 (같은 코드 54, 다름 10), LLM만 35, 아원만 52. 코드가 다른 짝(코더→LLM): ?→N 3, ?→P 1, D→P 2, N→P 3, P→N 1

## 3. 두 코더가 같은데 LLM만 다른 영상

- `7tSLVftkkp4` 정의당 1구간: has_N;has_attack | 원석 P, 아원 P, LLM PN
- `uL3Du_u8Rcw` 정의당 3구간: has_P | 원석 N, 아원 N, LLM PN
- `2rGOdUE69Gk` 개혁신당 4구간: has_P | 원석 N, 아원 N, LLM PN
- `g14tEHdDg8M` 더불어민주당 4구간: has_P;unclassified | 원석 -, 아원 -, LLM P

## 4. 두 코더가 갈린 영상의 LLM 판정

- `H-HKEgWwl5U` 국민의힘 1구간: has_attack | 원석 P, 아원 P?, LLM P
- `d1gtjtI8qAw` 국민의힘 3구간: has_D;has_attack | 원석 P, 아원 PD, LLM PD
- `Kfh_BMvopEI` 더불어민주당 3구간: has_N;has_attack | 원석 P, 아원 PN, LLM PN
- `b3bWt4SyTQ4` 정의당 3구간: has_attack | 원석 P?, 아원 P, LLM P
- `Hyo1UFlVbaU` 개혁신당 4구간: has_P | 원석 PN, 아원 N, LLM PN
- `rWTPTsf2Ld4` 정의당 4구간: has_P;has_D | 원석 PND, 아원 N, LLM PN
- `1HIkQa-AgoI` 조국혁신당 4구간: has_P;has_D;has_attack | 원석 D?, 아원 P, LLM P
- `zFc_9hlrNpg` 조국혁신당 5구간: has_N;has_D | 원석 PN, 아원 PD?, LLM PND