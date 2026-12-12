"""조원별 받아쓰기 결과를 하나로 합치고, 담당 목록 대비 진행률을 보여준다.

실행: python -I scripts/merge_transcripts.py   (팀프로젝트 폴더에서)
입력
  - data/transcripts/transcripts.csv       : 원석 컴퓨터 결과 (분담 전 처리분 포함)
  - data/transcripts/transcripts_awon.csv  : 아원 결과 (드라이브 01_데이터/transcripts에서 받아 data/transcripts/에 둠)
  - data/transcripts/transcripts_yuri.csv  : 유리 결과
  - data/assign/assign_*.csv       : 담당 목록
출력
  - data/transcripts/transcripts_all.csv   : 영상 1개당 1줄. 같은 영상이 여러 번 있으면 ok > no_speech > 오류 순으로 하나만 남김
"""
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TR = DATA / "transcripts"
SOURCES = {"wonseok": TR / "transcripts.csv",
           "awon": TR / "transcripts_awon.csv",
           "yuri": TR / "transcripts_yuri.csv",
           # 끝까지 다운로드가 안 된 영상(연령 제한 등)을 조원이 영상을 보며 직접 타자로 받아쓴 것.
           # model = manual_typing, Whisper 품질 지표(avg_logprob 등)는 비어 있음
           "awon_manual": TR / "transcripts_manual.csv"}
RANK = {"ok": 0, "no_speech": 1, "download_error": 2, "transcribe_error": 3}


def main():
    frames = []
    for who, p in SOURCES.items():
        if not p.exists():
            print(f"- {p.name} 없음 (건너뜀)")
            continue
        t = pd.read_csv(p, encoding="utf-8-sig", dtype={"id": str})
        t["transcribed_by"] = who
        frames.append(t)
    allt = pd.concat(frames, ignore_index=True)
    allt["_rank"] = allt["status"].map(RANK).fillna(9)
    allt = allt.sort_values(["id", "_rank"]).drop_duplicates("id").drop(columns="_rank")

    # 정당·채널 정보는 마스터 목록 기준으로 다시 붙임 (예전 열 구성 결과도 맞춰짐)
    master = pd.read_csv(DATA / "shorts_all.csv", encoding="utf-8-sig", dtype={"id": str})
    meta = ["party", "actor_name", "actor_type", "date", "title", "duration"]
    allt = allt.drop(columns=[c for c in meta if c in allt.columns]).merge(
        master[["id"] + meta], on="id", how="left")
    cols = ["id"] + meta + [c for c in allt.columns if c not in ["id"] + meta]
    allt = allt[cols].sort_values(["date", "party", "id"])
    out = TR / "transcripts_all.csv"
    allt.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\n{out.name}: {len(allt)}개  상태별 {allt['status'].value_counts().to_dict()}")

    # 진행률: 담당 목록 기준
    finished = set(allt.loc[allt["status"].isin(["ok", "no_speech"]), "id"])
    print(f"\n{'담당':<8} {'전체':>6} {'완료':>6} {'진행률':>7}   우선순위별 완료/전체")
    for who in SOURCES:
        a = DATA / "assign" / f"assign_{who}.csv"
        if not a.exists():
            continue
        df = pd.read_csv(a, encoding="utf-8-sig", dtype={"id": str})
        df["done"] = df["id"].isin(finished)
        per = {int(k): f"{g['done'].sum()}/{len(g)}" for k, g in df.groupby("priority")}
        print(f"{who:<8} {len(df):>6} {df['done'].sum():>6} {df['done'].mean():>7.0%}   {per}")


if __name__ == "__main__":
    main()
