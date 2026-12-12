"""남은 받아쓰기 대상을 조원 3명에게 오디오 길이 기준으로 고르게 나눈다.

실행: python -I scripts/split_assignments.py   (팀프로젝트 폴더에서)
입력: data/shorts_all.csv, data/transcripts/transcripts.csv (이미 끝난 영상은 제외)
출력: data/assign/assign_wonseok.csv, assign_awon.csv, assign_yuri.csv
  - shorts_all.csv와 같은 열 + priority (1·2·3, 숫자가 작을수록 먼저 처리)
  - transcribe_shorts.py는 priority 열이 있으면 priority → 날짜 순서로 처리한다.

우선순위 (run_all_transcribe.sh와 같음. 구간 경계가 미확정이라 선거일 D-90 ~ D+7로 넉넉하게)
  1. 정당 채널 × 선거 주변 구간
  2. 후보 채널 × 대선 구간
  3. 정당 채널 × 나머지 기간 (2021-07-01 이후)
각 우선순위 안에서 따로 균등 분배하므로, 세 명 모두 1번 묶음부터 끝내게 된다.
"""
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MEMBERS = ["wonseok", "awon", "yuri"]  # 장원석, 최아원, 팜 응우옌(유리)

PARTY_WINDOWS = [("2021-12-09", "2022-06-08"),   # 1구간: 20대 대선 + 8회 지선
                 ("2024-01-11", "2024-04-17"),   # 2구간: 22대 총선
                 ("2024-12-03", "2025-06-10"),   # 3·4구간: 비상계엄 ~ 21대 대선
                 ("2026-03-05", "2026-06-10")]   # 5구간: 9회 지선
CAND_WINDOWS = [("2021-12-09", "2022-03-09"), ("2025-04-04", "2025-06-03")]


def in_windows(dates, windows):
    m = pd.Series(False, index=dates.index)
    for a, b in windows:
        m |= (dates >= a) & (dates <= b)
    return m


def main():
    df = pd.read_csv(ROOT / "data" / "shorts_all.csv", encoding="utf-8-sig", dtype={"id": str})
    party, cand = df["actor_type"] == "party", df["actor_type"] == "candidate"
    p1 = party & in_windows(df["date"], PARTY_WINDOWS)
    p2 = cand & in_windows(df["date"], CAND_WINDOWS)
    p3 = party & (df["date"] >= "2021-07-01") & ~p1
    df["priority"] = None
    df.loc[p3, "priority"] = 3
    df.loc[p2, "priority"] = 2
    df.loc[p1, "priority"] = 1
    df = df[df["priority"].notna()].copy()

    tr = ROOT / "data" / "transcripts" / "transcripts.csv"
    if tr.exists():
        t = pd.read_csv(tr, encoding="utf-8-sig", dtype={"id": str})
        done = set(t.loc[t["status"].isin(["ok", "no_speech"]), "id"])
        df = df[~df["id"].isin(done)]
        print(f"이미 받아쓴 {len(done)}개 제외")

    # 우선순위마다 긴 영상부터, 지금까지 배정된 시간이 가장 적은 사람에게 배정
    load = {m: 0 for m in MEMBERS}
    df["member"] = None
    for pr in (1, 2, 3):
        sub = df[df["priority"] == pr].sort_values("duration", ascending=False)
        for idx, dur in sub["duration"].items():
            m = min(MEMBERS, key=lambda k: load[k])
            df.at[idx, "member"] = m
            load[m] += dur

    out = ROOT / "data" / "assign"
    out.mkdir(exist_ok=True)
    print(f"{'조원':<8} {'개수':>6} {'오디오(시간)':>12}  우선순위별 개수")
    for m in MEMBERS:
        sub = df[df["member"] == m].drop(columns="member").sort_values(["priority", "date", "party"])
        sub.to_csv(out / f"assign_{m}.csv", index=False, encoding="utf-8-sig")
        per = sub["priority"].value_counts().sort_index().to_dict()
        print(f"{m:<8} {len(sub):>6} {sub['duration'].sum() / 3600:>12.1f}  {per}")


if __name__ == "__main__":
    main()
