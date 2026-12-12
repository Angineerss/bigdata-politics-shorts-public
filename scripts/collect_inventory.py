"""2단계: 채널별 쇼츠 목록 + 메타데이터 수집 (YouTube Data API v3, 영상·자막 다운로드 없음)

- 쇼츠 목록: 채널 ID의 'UC'를 'UUSH'로 바꾼 플레이리스트 (playlistItems.list)
- 메타데이터: videos.list (50개씩) → title, publishedAt, duration, viewCount
- 날짜는 원본(UTC) 그대로 저장하고 Asia/Seoul로 변환한 값도 함께 저장
- 메타데이터를 못 받은 영상(삭제·비공개 등)은 버리지 않고 missing_date=1
- API 키는 환경 변수 YOUTUBE_API_KEY에서 읽고 어디에도 기록하지 않음

실행: python -I scripts/collect_inventory.py   (팀프로젝트 폴더에서)
출력: data/collection/01_inventory/ (원본: 기말 과제/shorts-strategy/scripts/collect_inventory.py)
"""
import csv, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "data" / "collection"
KEY = os.environ.get("YOUTUBE_API_KEY") or sys.exit("YOUTUBE_API_KEY not set")
KST = timezone(timedelta(hours=9))
BASE = "https://www.googleapis.com/youtube/v3/"
QUOTA = {"units": 0}
FIELDS = ["video_id", "title", "url", "channel_id", "actor_type", "actor_name",
          "published_at_raw", "published_at_kst", "published_date_kst",
          "duration_raw", "duration_sec", "view_count", "like_count", "comment_count",
          "description", "tags", "missing_date", "collected_at_kst"]


def api(endpoint, **params):
    params["key"] = KEY
    url = BASE + endpoint + "?" + urllib.parse.urlencode(params)
    for attempt in range(6):
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                QUOTA["units"] += 1
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 404:
                return {"_404": True, "body": body[:200]}
            if e.code in (429, 500, 502, 503) and attempt < 5:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"HTTP {e.code} {endpoint}: {body[:300]}")
        except urllib.error.URLError:
            if attempt < 5:
                time.sleep(2 ** attempt * 2)
                continue
            raise


def iso_dur(s):
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    if not m:
        return ""
    d, h, mi, se = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + se


def shorts_ids(channel_id):
    pl = "UUSH" + channel_id[2:]
    ids, token = [], None
    while True:
        p = {"part": "contentDetails", "playlistId": pl, "maxResults": 50}
        if token:
            p["pageToken"] = token
        d = api("playlistItems", **p)
        if d.get("_404"):
            return ids, "shorts playlist 404 (쇼츠 없음 또는 비공개)"
        ids += [it["contentDetails"]["videoId"] for it in d.get("items", [])]
        token = d.get("nextPageToken")
        if not token:
            return ids, ""
        time.sleep(0.2)


def main():
    channels = {}
    with open(ROOT / "00_scope" / "channels.csv", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["channel_id"]:
                channels.setdefault(r["channel_id"], r)
    out_dir = ROOT / "01_inventory"
    summary = []
    for cid, r in channels.items():
        collected = datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S%z")
        ids, note = shorts_ids(cid)
        ids = list(dict.fromkeys(ids))
        meta = {}
        for i in range(0, len(ids), 50):
            d = api("videos", part="snippet,contentDetails,statistics", id=",".join(ids[i:i + 50]), maxResults=50)
            for it in d.get("items", []):
                meta[it["id"]] = it
            time.sleep(0.2)
        rows = []
        for vid in ids:
            it = meta.get(vid)
            row = {k: "" for k in FIELDS}
            row.update(video_id=vid, url=f"https://www.youtube.com/shorts/{vid}", channel_id=cid,
                       actor_type=r["actor_type"], actor_name=r["actor_name"], collected_at_kst=collected)
            if it:
                raw = it["snippet"].get("publishedAt", "")
                row["title"] = it["snippet"].get("title", "")
                row["published_at_raw"] = raw
                if raw:
                    k = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(KST)
                    row["published_at_kst"] = k.strftime("%Y-%m-%dT%H:%M:%S%z")
                    row["published_date_kst"] = k.strftime("%Y-%m-%d")
                row["duration_raw"] = it["contentDetails"].get("duration", "")
                row["duration_sec"] = iso_dur(row["duration_raw"])
                st = it.get("statistics", {})
                row["view_count"] = st.get("viewCount", "")
                row["like_count"] = st.get("likeCount", "")
                row["comment_count"] = st.get("commentCount", "")
                row["description"] = it["snippet"].get("description", "")
                row["tags"] = "|".join(it["snippet"].get("tags", []))
            row["missing_date"] = 0 if row["published_date_kst"] else 1
            rows.append(row)
        with open(out_dir / f"{cid}.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=FIELDS)
            w.writeheader()
            w.writerows(rows)
        miss = sum(x["missing_date"] for x in rows)
        summary.append({"channel_id": cid, "actor_name": r["actor_name"], "actor_type": r["actor_type"],
                        "api_shorts_ids": len(ids), "missing_date": miss, "note": note, "collected_at_kst": collected})
        print(f"{r['actor_name']:<20} {cid} shorts={len(ids)} missing_date={miss} {note}", flush=True)
    with open(out_dir / "_collection_summary.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    print("API requests (units):", QUOTA["units"])


if __name__ == "__main__":
    main()
