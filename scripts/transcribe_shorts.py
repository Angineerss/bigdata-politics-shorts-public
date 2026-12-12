"""유튜브 숏츠 오디오를 내려받아 faster-whisper로 한국어 자막을 추출한다.

실행 환경: C:\\Users\\user\\.venvs\\shorts-whisper (Python 3.12, faster-whisper, yt-dlp, pandas)
ffmpeg 불필요: yt-dlp는 원본 오디오(m4a/webm)만 받고, faster-whisper가 PyAV로 직접 디코딩한다.

예시
  # 시험: 정당별 2개씩, 2025 대선 구간
  python transcribe_shorts.py --start 2025-04-04 --end 2025-06-03 --per-party 2 --out ../data/transcripts/transcripts_pilot.csv

  # 본 실행: 구간 전체 (중단돼도 다시 실행하면 이미 끝난 영상은 건너뜀)
  python transcribe_shorts.py --start 2025-04-04 --end 2025-06-03 --out ../data/transcripts/transcripts.csv

출력 CSV 열
  id, party, date, title, duration, text, n_segments, avg_logprob, no_speech_prob,
  speech_sec, status, model, download_sec, transcribe_sec, rtf
  - status: ok / no_speech(음성 없음, 화면 자막만 있는 영상 등) / download_error / transcribe_error
  - rtf: 처리시간 ÷ 영상길이 (1보다 작을수록 빠름)
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
import time
from pathlib import Path

import pandas as pd

DEFAULT_INPUT = (
    Path(__file__).resolve().parents[1] / "data" / "shorts_all.csv"
)  # merge_inventory.py가 만든 12개 채널 통합 목록
DEFAULT_AUDIO_DIR = Path.home() / "shorts_audio"  # OneDrive 밖: 오디오 파일이 동기화되지 않게

# Whisper가 음악·무음 구간에서 지어내는 대표적인 문장 (필요하면 추가)
HALLUCINATIONS = [
    r"시청해\s*주셔서\s*감사합니다",
    r"구독과\s*좋아요",
    r"좋아요와\s*구독",
    r"구독\s*부탁",
    r"다음\s*영상에서\s*만나요",
    r"MBC\s*뉴스\s*\S+입니다",
    r"자막\s*제공",
    r"한글자막\s*by",
]
HALLU_RE = re.compile("|".join(HALLUCINATIONS))

FIELDS = [
    "id", "party", "actor_name", "actor_type", "date", "title", "duration", "text", "n_segments",
    "avg_logprob", "no_speech_prob", "speech_sec", "status", "model",
    "download_sec", "transcribe_sec", "rtf",
]


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--input", type=Path, default=DEFAULT_INPUT, help="숏츠 목록 CSV (id, party, date, title, duration 열 필요)")
    p.add_argument("--out", type=Path, required=True, help="결과 CSV (이미 있으면 이어서 기록)")
    p.add_argument("--audio-dir", type=Path, default=DEFAULT_AUDIO_DIR)
    p.add_argument("--start", help="시작일 YYYY-MM-DD (포함)")
    p.add_argument("--end", help="종료일 YYYY-MM-DD (포함)")
    p.add_argument("--party", action="append", help="정당 이름 (여러 번 지정 가능)")
    p.add_argument("--actor-type", choices=["party", "candidate"], help="채널 종류 (shorts_all.csv의 actor_type 열)")
    p.add_argument("--ids", nargs="+", help="특정 영상 ID만 처리")
    p.add_argument("--per-party", type=int, help="정당별 무작위 표본 개수 (시험용)")
    p.add_argument("--limit", type=int, help="최대 처리 개수")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--model", default="large-v3-turbo", help="tiny/base/small/medium/large-v3/large-v3-turbo")
    p.add_argument("--compute-type", default="int8", help="CPU는 int8 권장")
    p.add_argument("--threads", type=int, default=0, help="CPU 스레드 수 (0=자동)")
    p.add_argument("--keep-audio", action="store_true", help="처리 후 오디오 파일을 지우지 않음")
    return p.parse_args()


def select_videos(a: argparse.Namespace) -> pd.DataFrame:
    df = pd.read_csv(a.input, encoding="utf-8-sig", dtype={"id": str})
    df["date"] = df["date"].astype(str)
    if a.ids:
        df = df[df["id"].isin(a.ids)]
    if a.start:
        df = df[df["date"] >= a.start]
    if a.end:
        df = df[df["date"] <= a.end]
    if a.party:
        df = df[df["party"].isin(a.party)]
    if a.actor_type:
        df = df[df["actor_type"] == a.actor_type]
    if a.per_party:
        df = df.sample(frac=1, random_state=a.seed)  # 섞은 뒤 정당별 앞에서 n개
        df = df[df.groupby("party").cumcount() < a.per_party]
    # 담당 목록(assign_*.csv)에는 priority 열이 있음: 우선순위 → 날짜 순서로 처리
    order = ["priority", "date", "party"] if "priority" in df.columns else ["date", "party"]
    df = df.sort_values(order)
    if a.limit:
        df = df.head(a.limit)
    return df


def done_ids(out: Path) -> set[str]:
    if not out.exists():
        return set()
    prev = pd.read_csv(out, encoding="utf-8-sig", dtype={"id": str})
    # 성공(ok)·음성없음(no_speech)만 건너뛰고, 실패한 영상은 다음 실행 때 다시 시도
    return set(prev.loc[prev["status"].isin(["ok", "no_speech"]), "id"])


def download(video_id: str, audio_dir: Path) -> Path:
    import yt_dlp

    audio_dir.mkdir(parents=True, exist_ok=True)
    existing = list(audio_dir.glob(f"{video_id}.*"))
    if existing:
        return existing[0]
    opts = {
        "format": "bestaudio[ext=m4a]/bestaudio",
        "outtmpl": str(audio_dir / "%(id)s.%(ext)s"),
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/shorts/{video_id}", download=True)
        return Path(ydl.prepare_filename(info))


def transcribe(model, path: Path) -> dict:
    segments, info = model.transcribe(
        str(path),
        language="ko",
        beam_size=5,
        vad_filter=True,  # 말소리 없는 구간(BGM만 나오는 부분)을 건너뜀
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,  # 같은 문장 반복 환각 줄이기
    )
    kept, logprobs, nospeech, speech = [], [], [], 0.0
    for s in segments:
        t = s.text.strip()
        if not t or HALLU_RE.search(t):
            continue
        kept.append(t)
        logprobs.append(s.avg_logprob)
        nospeech.append(s.no_speech_prob)
        speech += s.end - s.start
    mean = lambda xs: round(sum(xs) / len(xs), 3) if xs else None
    return {
        "text": " ".join(kept),
        "n_segments": len(kept),
        "avg_logprob": mean(logprobs),
        "no_speech_prob": mean(nospeech),
        "speech_sec": round(speech, 1),
        "status": "ok" if kept else "no_speech",
    }


def main() -> None:
    a = parse_args()
    todo = select_videos(a)
    skip = done_ids(a.out)
    todo = todo[~todo["id"].isin(skip)]
    print(f"대상 {len(todo)}개 (이미 처리 {len(skip)}개 건너뜀), 모델 {a.model}", flush=True)
    if todo.empty:
        return

    from faster_whisper import WhisperModel

    t0 = time.time()
    model = WhisperModel(a.model, device="cpu", compute_type=a.compute_type, cpu_threads=a.threads)
    print(f"모델 로드 {time.time() - t0:.0f}초", flush=True)

    a.out.parent.mkdir(parents=True, exist_ok=True)
    new_file = not a.out.exists()
    with open(a.out, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            w.writeheader()
        for i, r in enumerate(todo.itertuples(index=False), 1):
            row = {k: getattr(r, k, None) for k in ("id", "party", "actor_name", "actor_type", "date", "title", "duration")}
            row["model"] = a.model
            try:
                t = time.time()
                path = download(r.id, a.audio_dir)
                row["download_sec"] = round(time.time() - t, 1)
            except Exception as e:  # 비공개·삭제 영상 등
                row.update(status="download_error", text=str(e)[:200])
                w.writerow(row); f.flush()
                print(f"[{i}/{len(todo)}] {r.id} 다운로드 실패: {e}", flush=True)
                continue
            try:
                t = time.time()
                row.update(transcribe(model, path))
                row["transcribe_sec"] = round(time.time() - t, 1)
                if r.duration and r.duration > 0:
                    row["rtf"] = round(row["transcribe_sec"] / r.duration, 2)
            except Exception as e:
                row.update(status="transcribe_error", text=str(e)[:200])
            w.writerow(row); f.flush()
            if not a.keep_audio and row["status"] != "transcribe_error":
                path.unlink(missing_ok=True)
            preview = (row.get("text") or "")[:60].replace("\n", " ")
            print(f"[{i}/{len(todo)}] {r.party} {r.id} {row['status']} "
                  f"{row.get('transcribe_sec')}s/{r.duration}s | {preview}", flush=True)

    print(f"완료: 총 {time.time() - t0:.0f}초", flush=True)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
