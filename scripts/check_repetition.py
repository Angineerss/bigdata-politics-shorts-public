"""받아쓰기 결과에서 Whisper 반복 환각(같은 구절이 되풀이됨)을 찾아낸다.

실행: python -I scripts/check_repetition.py [입력 CSV ...]   (팀프로젝트 폴더에서)
  기본 입력: data/transcripts/transcripts_all.csv가 있으면 그것, 없으면 data/transcripts/transcripts.csv
출력: data/repetition_flags.csv (점검 대상만, 점수 높은 순)

지표 (status == ok인 영상만)
  - compress_ratio : UTF-8 바이트 수 ÷ zlib 압축 후 바이트 수. 반복이 많을수록 큼.
                     Whisper 자체 기준과 같은 발상 (이 자료에서 중앙값 1.8, 99% 2.2. 3.0 이상이면 반복 의심)
  - top_ngram_share: 가장 많이 나온 어절 3-gram이 전체 3-gram에서 차지하는 비율
  - top_ngram      : 그 3-gram과 등장 횟수
  - chars_per_sec  : 말한 시간(speech_sec)당 글자 수. 한국어 발화는 보통 초당 4~8자,
                     12자를 넘으면 실제로 말한 것보다 글자가 많음(지어낸 반복) 의심
판정 (하나라도 해당하면 flag)
  - compress_ratio >= 3.0
  - 3-gram이 4회 이상 반복되고 top_ngram_share >= 0.15
  - chars_per_sec >= 12
"""
from __future__ import annotations

import sys
import zlib
from collections import Counter
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
TR = DATA / "transcripts"


def metrics(text: str, speech_sec) -> dict:
    text = str(text or "")
    words = text.split()
    raw = text.encode("utf-8")
    cr = len(raw) / len(zlib.compress(raw)) if raw else 0.0
    grams = [" ".join(words[i:i + 3]) for i in range(len(words) - 2)]
    top, cnt, share = "", 0, 0.0
    if grams:
        top, cnt = Counter(grams).most_common(1)[0]
        share = cnt / len(grams)
    cps = len(text.replace(" ", "")) / speech_sec if speech_sec and speech_sec > 0 else None
    return {"n_chars": len(text), "compress_ratio": round(cr, 2), "top_ngram": top,
            "top_ngram_count": cnt, "top_ngram_share": round(share, 2),
            "chars_per_sec": round(cps, 1) if cps is not None else None}


def main() -> None:
    paths = [Path(p) for p in sys.argv[1:]]
    if not paths:
        paths = [TR / "transcripts_all.csv"] if (TR / "transcripts_all.csv").exists() \
            else [TR / "transcripts.csv"]
    df = pd.concat([pd.read_csv(p, encoding="utf-8-sig", dtype={"id": str}) for p in paths],
                   ignore_index=True)
    df = df[df["status"] == "ok"].drop_duplicates("id").copy()
    m = pd.DataFrame([metrics(t, s) for t, s in zip(df["text"], df["speech_sec"])], index=df.index)
    df = df.join(m)

    rule_cr = df["compress_ratio"] >= 3.0
    rule_ng = (df["top_ngram_count"] >= 4) & (df["top_ngram_share"] >= 0.15)
    rule_cps = df["chars_per_sec"].fillna(0) >= 12
    df["reasons"] = (rule_cr.map({True: "압축비 ", False: ""}) + rule_ng.map({True: "3gram반복 ", False: ""})
                     + rule_cps.map({True: "초당글자 ", False: ""})).str.strip()
    flagged = df[df["reasons"] != ""].copy()
    flagged["score"] = flagged["compress_ratio"] + flagged["top_ngram_share"] * 5
    flagged = flagged.sort_values("score", ascending=False)

    cols = ["id", "party", "actor_name", "date", "duration", "speech_sec", "n_chars", "compress_ratio",
            "top_ngram_share", "top_ngram_count", "top_ngram", "chars_per_sec", "reasons", "text"]
    out = DATA / "repetition_flags.csv"
    flagged[[c for c in cols if c in flagged.columns]].to_csv(out, index=False, encoding="utf-8-sig")

    n = len(df)
    print(f"점검 대상(ok) {n}개 → 반복 의심 {len(flagged)}개 ({len(flagged) / max(n, 1):.1%})")
    print(f"  압축비≥3.0: {rule_cr.sum()}  3gram반복: {rule_ng.sum()}  초당글자≥12: {rule_cps.sum()}")
    print(f"  압축비 분포: 중앙값 {df['compress_ratio'].median():.2f}, 95% {df['compress_ratio'].quantile(.95):.2f}")
    if "party" in flagged.columns and len(flagged):
        print("  정당별:", flagged["party"].value_counts().to_dict())
    print(f"→ {out.relative_to(ROOT)}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    main()
