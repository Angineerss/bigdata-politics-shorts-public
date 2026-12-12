"""테스트 80개: LLM 오류 진단 (집계만). evaluate_llm_test80.py, evaluate_llm_units_test80.py의 보충

세 가지를 확인한다.
  1. 놓친 정답 단위가 '같은 유형의 반복'인가
     - 짝이 안 맞은 정답 단위(묶음·놓침)마다, 같은 영상에서
       (a) LLM 영상 라벨에 같은 코드가 있는지 (있으면 영상 포함률은 그대로 맞음)
       (b) 같은 코드의 다른 정답 단위를 LLM이 짝 맞춰 잡았는지 (엄격한 의미의 '반복 표현')
       (c) LLM이 그 영상에서 단위를 하나도 뽑지 않았는지
  2. LLM 미분류 판정과 '단위 0개' 영상의 관계, 라벨별 미탐(FN)이 어디서 나왔나
     - 미분류 오탐, LLM 단위 0개 영상, 그 교집합
     - 라벨별 FN 중 LLM이 미분류로 판정한 영상 수
     - D 미탐 중 LLM이 N으로 판정한 영상 수 (공격 강도를 한 단계 낮춤)
     - LLM 영상 라벨과 LLM 단위 코드가 서로 맞는지
  3. 칸 가중 포함률 차이(w_rate_diff)를 만드는 칸
     - 가중치 = coding_sample_276.csv test_weight (칸 모집단 N / 칸 테스트 수). 조회수 가중이 아님
     - 칸(구간 × 정당)별 기여 = Σ_칸 w_i (정답_i − LLM_i) / Σ w, 오류 영상의 평균 가중치 / 전체 평균 가중치

입력 : evaluate_llm_test80.py, evaluate_llm_units_test80.py와 같음 (정답지·코더 시트 _AI입력금지 포함)
출력 : output/test80/test80_llm_diagnostics.md (집계만, 영상 ID·원문 없음), 같은 내용을 화면에 출력
실행 : python -I scripts/diagnose_llm_test80.py [--tag test80]
       정답지·코더 시트(_AI입력금지)를 읽으므로 사용자 터미널에서 실행한다 (CLAUDE.md 5장)
"""
import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import evaluate_llm_test80 as ev  # noqa: E402
import evaluate_llm_units_test80 as eu  # noqa: E402

CODES = ["P", "N", "D"]
LABELS = ["P", "N", "D", "attack"]


def pc(a, b):
    return f"{a}/{b} ({100 * a / b:.0f}%)" if b else f"{a}/0"


def tbl(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="test80")
    ap.add_argument("--gold", type=Path, default=ev.GOLD_DEFAULT)
    ap.add_argument("--coder-dir", default=str(eu.CODER_DIR_DEFAULT))
    ap.add_argument("--out", type=Path, default=ev.D / "test80_llm_diagnostics.md")
    args = ap.parse_args()

    vcomp = ev.read_csv(ev.VIDEO_COMPARE)
    meta = {r["id"]: r for r in ev.read_csv(ev.SAMPLE)}
    gold_v, _ = ev.load_gold(args.gold, vcomp)
    llm_v, status, _, _ = ev.load_llm(args.tag)
    coders = eu.load_coders(args.coder_dir)
    gold_u, _, _ = eu.load_gold(args.gold, coders)
    llm_u, _ = eu.load_llm(args.tag)
    ids = sorted(i for i in gold_v if i in llm_v)
    assert len(ids) == 80, f"평가 영상 {len(ids)}개 (기대 80)"

    md = ["# 테스트 80: LLM 오류 진단", "",
          f"`scripts/diagnose_llm_test80.py --tag {args.tag}`로 생성. 집계만 담음(영상 ID·원문 없음).",
          "단위 짝짓기·'들어 있음' 판정은 evaluate_llm_units_test80.py 기본 규칙과 같음.", ""]

    # ---------- 1. 놓친 단위가 같은 유형의 반복인가 ----------
    c = Counter()
    lost_pairs = Counter()  # (영상, 코드): 정답 단위는 있는데 LLM 영상 라벨에 그 코드가 없음
    for v in ids:
        r, p = gold_u.get(v, []), llm_u.get(v, [])
        m = eu.match_idx(r, p)
        mr = {i for i, _ in m}
        matched_codes = {r[i][1] for i in mr}
        for code in {x for _, x in r}:
            if not llm_v[v][code]:
                lost_pairs[code] += 1
        for i, (q, code) in enumerate(r):
            if i in mr:
                continue
            kind = "merged" if any(eu.inside(q, pq) for pq, _ in p) else "missed"
            for k in (kind, "unmatched"):
                c[(k, code, "n")] += 1
                c[(k, code, "label")] += int(bool(llm_v[v][code]))
                c[(k, code, "repeat")] += int(code in matched_codes)
                c[(k, code, "zero")] += int(not p)

    md += ["## 1. 짝 안 맞은 정답 단위가 같은 유형의 반복인가", "",
           "- (a) 영상 라벨 유지 = 같은 영상의 LLM 영상 라벨에 같은 코드가 있음 → 이 단위를 놓쳐도 영상 포함률은 맞음",
           "- (b) 반복 = 같은 영상에서 같은 코드의 다른 정답 단위를 LLM이 짝 맞춰 잡음 (엄격한 의미의 '같은 유형의 반복 표현')",
           "- (c) 단위 0개 = LLM이 그 영상에서 단위를 하나도 뽑지 않음", ""]
    rows = []
    for kind, klab in (("missed", "놓침"), ("merged", "묶음"), ("unmatched", "합계")):
        for code in CODES + ["전체"]:
            cs = CODES if code == "전체" else [code]
            n = sum(c[(kind, x, "n")] for x in cs)
            rows.append([klab, code, n] + [pc(sum(c[(kind, x, k)] for x in cs), n) for k in ("label", "repeat", "zero")])
    md += tbl(["구분", "코드", "단위 수", "(a) 영상 라벨 유지", "(b) 반복", "(c) 단위 0개"], rows)
    md += ["", "정답 단위가 있는데 LLM 영상 라벨에 그 코드가 없는 (영상, 코드) 수: "
           + ", ".join(f"{k} {lost_pairs[k]}" for k in CODES), ""]

    # ---------- 2. 미분류·단위 0개·FN의 출처 ----------
    S = lambda f: {v for v in ids if f(v)}  # noqa: E731
    llm_uncl = S(lambda v: llm_v[v]["unclassified"])
    gold_uncl = S(lambda v: gold_v[v]["unclassified"])
    zero_llm = S(lambda v: not llm_u.get(v))
    zero_llm_gold_has = zero_llm & S(lambda v: bool(gold_u.get(v)))
    uncl_fp = llm_uncl - gold_uncl
    md += ["## 2. 미분류·단위 0개 영상과 미탐(FN)의 출처", "",
           f"- LLM 미분류 영상 {len(llm_uncl)}개 (정답 미분류 {len(gold_uncl)}개), 그중 오탐 {len(uncl_fp)}개",
           f"- LLM 단위 0개 영상 {len(zero_llm)}개, 그중 정답 단위가 있는 영상 {len(zero_llm_gold_has)}개",
           f"- 미분류 오탐 ∩ (LLM 단위 0개이고 정답 단위 있음): {len(uncl_fp & zero_llm_gold_has)}개",
           f"- LLM 미분류 ∩ LLM 단위 0개: {len(llm_uncl & zero_llm)}개", ""]
    rows = []
    for lab in LABELS:
        fn = S(lambda v: gold_v[v][lab] and not llm_v[v][lab])
        fp = S(lambda v: not gold_v[v][lab] and llm_v[v][lab])
        rows.append([lab, len(fn), len(fn & llm_uncl), len(fn & zero_llm), len(fp)])
    md += tbl(["라벨", "미탐(FN)", "그중 LLM 미분류", "그중 LLM 단위 0개", "오탐(FP)"], rows)
    d_fn = S(lambda v: gold_v[v]["D"] and not llm_v[v]["D"])
    d_fn_n = d_fn & S(lambda v: llm_v[v]["N"])
    md += ["", f"- D 미탐 {len(d_fn)}개 중 LLM이 N으로 판정한 영상 {len(d_fn_n)}개 (공격 강도를 한 단계 낮춤)"]
    incons = Counter()
    for v in ids:
        ucodes = {x for _, x in llm_u.get(v, [])}
        for code in CODES:
            if bool(llm_v[v][code]) != (code in ucodes):
                incons[code] += 1
    md += [f"- LLM 영상 라벨과 LLM 단위 코드가 어긋나는 영상 수: " + ", ".join(f"{k} {incons[k]}" for k in CODES), ""]

    # ---------- 3. 칸 가중 포함률 차이를 만드는 칸 ----------
    w = {v: float(meta[v]["test_weight"]) for v in ids}
    W = sum(w.values())
    wbar = W / len(ids)
    cell = {v: f"{meta[v]['period']}구간·{meta[v]['party']}" for v in ids}
    cells = sorted(set(cell.values()))
    md += ["## 3. 칸 가중 포함률 차이(정답 − LLM)를 만드는 칸", "",
           "- 가중치 = test_weight (칸 모집단 N / 칸 테스트 수). 조회수 가중이 아니며, 칸 가중 포함률은 모집단 수준 추정",
           "- 기여 = Σ_칸 w_i (정답_i − LLM_i) / Σ w. 모든 칸의 기여를 더하면 전체 차이",
           f"- 영상 평균 가중치 {wbar:.2f}", ""]
    for lab in LABELS:
        diff = sum(w[v] * (gold_v[v][lab] - llm_v[v][lab]) for v in ids) / W
        unw = sum(gold_v[v][lab] - llm_v[v][lab] for v in ids) / len(ids)
        fn = [v for v in ids if gold_v[v][lab] and not llm_v[v][lab]]
        fp = [v for v in ids if not gold_v[v][lab] and llm_v[v][lab]]
        mw = lambda xs: (sum(w[v] for v in xs) / len(xs) / wbar) if xs else float("nan")  # noqa: E731
        md += [f"### {lab}: 칸 가중 차이 {100 * diff:+.1f}%p (단순 차이 {100 * unw:+.1f}%p)", "",
               f"- 미탐 {len(fn)}개의 평균 가중치 = 전체 평균의 {mw(fn):.2f}배, 오탐 {len(fp)}개 = {mw(fp):.2f}배", ""]
        rows = []
        for ce in cells:
            vs = [v for v in ids if cell[v] == ce]
            contrib = sum(w[v] * (gold_v[v][lab] - llm_v[v][lab]) for v in vs) / W
            nfn = sum(1 for v in vs if v in fn)
            nfp = sum(1 for v in vs if v in fp)
            rows.append((abs(contrib), [ce, len(vs), f"{w[vs[0]]:.2f}", f"{100 * sum(w[v] for v in vs) / W:.1f}%",
                                        nfn, nfp, f"{100 * contrib:+.1f}%p"]))
        rows = [r for a, r in sorted(rows, key=lambda x: -x[0]) if a > 0]
        md += tbl(["칸", "영상", "가중치", "가중치 비중", "미탐", "오탐", "차이 기여"], rows) if rows else ["(차이 없음)"]
        md += [""]

    # 정당별 합산 기여
    md += ["### 정당별 합산 기여 (칸 가중 차이, %p)", ""]
    parties = sorted({meta[v]["party"] for v in ids})
    rows = []
    for pa in parties:
        vs = [v for v in ids if meta[v]["party"] == pa]
        rows.append([pa, len(vs)] + [f"{100 * sum(w[v] * (gold_v[v][lab] - llm_v[v][lab]) for v in vs) / W:+.1f}" for lab in LABELS])
    md += tbl(["정당", "영상"] + LABELS, rows) + [""]

    text = "\n".join(md) + "\n"
    args.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"저장: {args.out}")


if __name__ == "__main__":
    main()
