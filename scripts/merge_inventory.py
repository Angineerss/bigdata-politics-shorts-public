"""채널별 숏츠 목록(data/collection/01_inventory/*.csv)을 하나의 마스터 목록으로 합친다.

실행: python -I scripts/merge_inventory.py   (팀프로젝트 폴더에서)
출력: data/shorts_all.csv
  id, party, actor_name, actor_type, channel_id, date, posted_kst, duration,
  view_count, like_count, comment_count, title, description, tags, collected_at_kst
  - party: 정당 채널이면 그 정당, 후보 채널이면 소속 정당 (00_scope/channels.csv 기준)
  - actor_type: party / candidate
  - date: 게시일(Asia/Seoul)
transcribe_shorts.py의 --input으로 그대로 쓸 수 있다 (id, party, date, title, duration 열 포함).
"""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
COL = ROOT / "data" / "collection"
OUT = ROOT / "data" / "shorts_all.csv"

FIELDS = ["id", "party", "actor_name", "actor_type", "channel_id", "date", "posted_kst",
          "duration", "view_count", "like_count", "comment_count", "title", "description",
          "tags", "collected_at_kst"]


def main():
    party_of = {}
    with open(COL / "00_scope" / "channels.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["channel_id"]:
                party_of[r["channel_id"]] = r["party"]

    rows, seen = [], set()
    for p in sorted((COL / "01_inventory").glob("UC*.csv")):
        with open(p, encoding="utf-8-sig") as f:
            for r in csv.DictReader(f):
                if r["video_id"] in seen or r["missing_date"] == "1":
                    continue
                seen.add(r["video_id"])
                rows.append({
                    "id": r["video_id"], "party": party_of[r["channel_id"]],
                    "actor_name": r["actor_name"], "actor_type": r["actor_type"],
                    "channel_id": r["channel_id"], "date": r["published_date_kst"],
                    "posted_kst": r["published_at_kst"], "duration": r["duration_sec"],
                    "view_count": r["view_count"], "like_count": r.get("like_count", ""),
                    "comment_count": r.get("comment_count", ""), "title": r["title"],
                    "description": r.get("description", ""), "tags": r.get("tags", ""),
                    "collected_at_kst": r["collected_at_kst"],
                })
    rows.sort(key=lambda x: (x["date"], x["party"], x["id"]))
    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)

    print(f"{OUT.name}: {len(rows)}개")
    summ = {}
    for r in rows:
        k = (r["party"], r["actor_name"])
        n, s = summ.get(k, (0, 0))
        summ[k] = (n + 1, s + int(r["duration"] or 0))
    for (party, actor), (n, s) in sorted(summ.items()):
        print(f"  {party:<10} {actor:<22} {n:>5}개  {s / 3600:6.1f}시간")
    print(f"  합계 오디오 {sum(s for _, s in summ.values()) / 3600:.1f}시간")


if __name__ == "__main__":
    main()
