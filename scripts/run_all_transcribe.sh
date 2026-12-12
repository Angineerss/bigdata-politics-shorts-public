#!/usr/bin/env bash
# 전체 숏츠 자막 추출을 우선순위 순서대로 실행한다. 결과는 모두 data/transcripts.csv 한 파일에 쌓인다.
# 중단돼도 같은 명령을 다시 실행하면 이미 끝난 영상(ok/no_speech)은 건너뛴다.
#
# 실행 (팀프로젝트 폴더에서):  bash scripts/run_all_transcribe.sh > data/transcribe_log.txt 2>&1
#
# 순서 (구간 경계가 아직 확정되지 않아 선거일 D-90 ~ D+7로 넉넉하게 잡음)
#   1. 정당 채널, 선거 주변 구간 (1·2·3·4·5구간)
#   2. 후보 채널, 대선 구간 (20대: 이재명·윤석열·심상정 / 21대: 이재명·김문수·이준석)
#   3. 정당 채널, 나머지 전체 기간 (2021-07-01 숏츠 국내 도입 이후)
set -u
cd "$(dirname "$0")/.."
PY="$HOME/.venvs/shorts-whisper/Scripts/python.exe"
OUT="data/transcripts.csv"
export PYTHONIOENCODING=utf-8

run() { echo "=== $(date '+%F %T') $*"; "$PY" -I scripts/transcribe_shorts.py --out "$OUT" "$@"; }

# 1. 정당 채널, 선거 주변
run --actor-type party --start 2021-12-09 --end 2022-06-08   # 1구간: 20대 대선(03-09) + 8회 지선(06-01)
run --actor-type party --start 2024-01-11 --end 2024-04-17   # 2구간: 22대 총선(04-10)
run --actor-type party --start 2024-12-03 --end 2025-06-10   # 3·4구간: 비상계엄 ~ 21대 대선(06-03)
run --actor-type party --start 2026-03-05 --end 2026-06-10   # 5구간: 9회 지선(06-03)

# 2. 후보 채널, 대선 구간
run --actor-type candidate --start 2021-12-09 --end 2022-03-09
run --actor-type candidate --start 2025-04-04 --end 2025-06-03

# 3. 정당 채널, 나머지 기간
run --actor-type party --start 2021-07-01

echo "=== $(date '+%F %T') 전체 완료"
