"""숏츠 화면 자막 OCR (음성 없는/자막 짧은 영상용).

영상 파일 폴더를 받아 1초 간격(--fps)으로 프레임을 뽑고 PaddleOCR(한국어)로 글자를 읽는다.
- 신뢰도 --min-score 미만 줄은 버림
- 영상 프레임의 --static-ratio 이상에 계속 나오는 줄은 로고·워터마크로 보고 제거
- 같은 줄이 이어서 나오면 한 번만 남김 (유사도 0.8 이상이면 같은 줄)
결과: id, n_frames, ocr_text  (줄은 " / "로 구분)

실행 (가상환경 shorts-ocr):
  python -I scripts/ocr_shorts.py --videos <영상폴더> --out data/ocr/ocr_text.csv
"""
import argparse, csv, os, sys
from difflib import SequenceMatcher
from pathlib import Path

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
import av
import numpy as np
from paddleocr import PaddleOCR


def frames(path, fps):
    with av.open(str(path)) as c:
        st = c.streams.video[0]
        nxt = 0.0
        for f in c.decode(st):
            t = float(f.time or 0)
            if t + 1e-6 >= nxt:
                nxt += 1.0 / fps
                yield f.to_ndarray(format="bgr24")


def similar(a, b):
    return SequenceMatcher(None, a, b).ratio() >= 0.8


def ocr_video(ocr, path, fps, min_score, static_ratio, min_h):
    per_frame = []
    for img in frames(path, fps):
        res = ocr.predict(img)
        lines = []
        for r in res:
            for txt, sc, box in zip(r["rec_texts"], r["rec_scores"], r["rec_polys"]):
                txt = txt.strip()
                ys = np.asarray(box)[:, 1]
                # 글자 높이가 화면의 min_h 미만이면 배경 간판·작은 글씨로 보고 제외
                if sc >= min_score and len(txt) >= 2 and (ys.max() - ys.min()) >= min_h * img.shape[0]:
                    lines.append((float(ys.min()), txt))
        lines.sort()  # 위에서 아래 순서
        per_frame.append([t for _, t in lines])
    n = len(per_frame)
    # 로고·워터마크: 대부분 프레임에 나오는 줄
    counts = {}
    for fl in per_frame:
        for t in set(fl):
            counts[t] = counts.get(t, 0) + 1
    static = {t for t, c in counts.items() if n >= 4 and c / n >= static_ratio}
    # 계속 떠 있는 줄은 핵심 문구(헤드라인)인 경우가 많아 지우지 않고 맨 앞에 한 번만 둔다
    out = sorted(static)
    for fl in per_frame:
        for t in fl:
            if t in static:
                continue
            if any(similar(t, o) for o in out):  # 영상 전체에서 한 번만
                continue
            out.append(t)
    return n, out, sorted(static)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--videos", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--fps", type=float, default=1.0)
    ap.add_argument("--min-score", type=float, default=0.8)
    ap.add_argument("--static-ratio", type=float, default=0.6)
    ap.add_argument("--min-height", type=float, default=0.025,
                    help="화면 높이 대비 최소 글자 높이")
    a = ap.parse_args()

    ocr = PaddleOCR(text_detection_model_name="PP-OCRv5_mobile_det",
                    text_recognition_model_name="korean_PP-OCRv5_mobile_rec",
                    use_doc_orientation_classify=False,
                    use_doc_unwarping=False, use_textline_orientation=False,
                    enable_mkldnn=False)  # paddle 3.3 oneDNN 버그 회피
    done = set()
    if Path(a.out).exists():
        done = {r["id"] for r in csv.DictReader(open(a.out, encoding="utf-8-sig"))}
    new = not Path(a.out).exists()
    with open(a.out, "a", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["id", "n_frames", "ocr_text", "static_removed"])
        for p in sorted(Path(a.videos).glob("*.mp4")):
            if p.stem in done:
                continue
            try:
                n, lines, static = ocr_video(ocr, p, a.fps, a.min_score, a.static_ratio, a.min_height)
                w.writerow([p.stem, n, " / ".join(lines), " / ".join(static)])
                fh.flush()
                print(f"{p.stem}: {n} frames, {len(lines)} lines", flush=True)
            except Exception as e:
                print(f"{p.stem}: FAIL {e}", file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
