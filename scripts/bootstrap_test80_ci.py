"""테스트 80개 코더 간 일치도(κ, α)의 부트스트랩 95% 신뢰구간.

입력: output/test80/test80_video_compare.csv (scripts/compare_pilot.py 결과, 영상 단위 0/1 라벨)
출력: output/test80/test80_agreement_ci.csv
방법: 영상을 복원추출(10,000회, seed 2026)해 κ·α를 다시 계산하고 백분위 2.5%·97.5%를 구간으로 쓴다.
      κ·α 식은 compare_pilot.py의 kappa_alpha와 같다(명목, 코더 2명, 결측 없음).
      표본에 한 값만 남아 α를 계산할 수 없는 재표본은 빼고 그 수를 n_undefined에 기록한다.
"""
import csv
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "output" / "test80" / "test80_video_compare.csv"
OUT = ROOT / "output" / "test80" / "test80_agreement_ci.csv"
LABELS = ["has_P", "has_N", "has_D", "has_Q", "has_attack", "unclassified"]
B = 10_000
SEED = 2026


def kappa_alpha(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    p1 = (sum(a) + sum(b)) / (2 * n)
    de = 2 * p1 * (1 - p1) * (2 * n) / (2 * n - 1)
    do = sum(x != y for x, y in zip(a, b)) / n
    alpha = 1 - do / de if de > 0 else float("nan")
    return kappa, alpha


def pct(xs, q):
    xs = sorted(xs)
    i = q * (len(xs) - 1)
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def main():
    with open(SRC, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    n = len(rows)
    rng = random.Random(SEED)
    idx_sets = [[rng.randrange(n) for _ in range(n)] for _ in range(B)]

    out = []
    for lab in LABELS:
        a = [int(float(r[f"{lab}_wonseok"])) for r in rows]
        b = [int(float(r[f"{lab}_awon"])) for r in rows]
        k0, a0 = kappa_alpha(a, b)
        ks, als, undef = [], [], 0
        for idx in idx_sets:
            k, al = kappa_alpha([a[i] for i in idx], [b[i] for i in idx])
            if al != al or k != k:  # NaN
                undef += 1
                continue
            ks.append(k)
            als.append(al)
        out.append({
            "label": lab, "n": n,
            "kappa": round(k0, 3), "kappa_lo": round(pct(ks, .025), 3), "kappa_hi": round(pct(ks, .975), 3),
            "alpha": round(a0, 3), "alpha_lo": round(pct(als, .025), 3), "alpha_hi": round(pct(als, .975), 3),
            "p_alpha_ge_667": round(sum(x >= .667 for x in als) / len(als), 3),
            "p_alpha_ge_800": round(sum(x >= .800 for x in als) / len(als), 3),
            "n_boot": B, "n_undefined": undef,
        })

    with open(OUT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        w.writeheader()
        w.writerows(out)
    w = csv.DictWriter(sys.stdout, fieldnames=list(out[0].keys()))
    w.writeheader()
    w.writerows(out)


if __name__ == "__main__":
    main()
