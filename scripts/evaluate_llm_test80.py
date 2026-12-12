"""테스트 80개: LLM 분류를 정답지와 비교해 평가한다 (방법론_LLM_메시지분류.md 4.4·4.5·6장)

입력
  정답지   : output/test80/test80_adjudication_AI입력금지.xlsx (조정 회의에서 노란 칸을 채운 파일, --gold로 바꿀 수 있음)
             - 조정 대상 영상: '영상_불일치' 시트의 정답 P/N/D
             - 조정 대상이 아닌 영상(두 코더의 라벨·단위가 모두 일치): 두 코더의 라벨을 그대로 정답으로 씀
  코더 판정: output/test80/test80_video_compare.csv (compare_pilot.py --set test 결과)
  LLM 결과 : output/llm/llm_videos_<tag>.csv (llm_classify.py export 결과, --tag 기본 test80)
  가중치   : data/coding_sample_276.csv 의 test_weight (칸 모집단 N / 칸 테스트 수)

출력 (output/test80/)
  test80_llm_eval.csv              라벨별 지표: 정확도, 정밀도, 재현율, F1, κ, α (LLM–정답지), κ (LLM–원석, LLM–아원),
                                   사람–사람 κ·α, 부트스트랩 95% CI, 칸 가중 정확도·F1·포함률, 사전 기준 판정
  test80_llm_by_party.csv          정당별 정답지 포함률 − LLM 포함률 (칸 가중, CI. 점검용, 방법론 6.3절)
  test80_llm_eval.md               요약: 지표 표, 혼동표, 라벨 조합 일치율, 조정 결과의 코더별 일치 비율, 실행 정보
  test80_gold_videos_AI입력금지.csv 영상별 정답 라벨 (출처: 조정/일치, 단위 시트와의 일관성 점검)
  test80_llm_errors_AI입력금지.csv  LLM과 정답지가 다른 영상 + LLM 의미 단위. '오류 범주'(H&K Table 5: B~F)를 사람이 채움

실행 : python -I scripts/evaluate_llm_test80.py [--tag test80] [--gold 경로]
화면에는 개수와 집계 지표만 출력한다(영상 ID·원문은 출력하지 않음).

규칙
  - 라벨: P, N, D, attack(N 또는 D), unclassified(P·N·D 모두 없음). 영상 단위 0/1
  - 코더 라벨은 compare_pilot.py 정의를 그대로 쓴다(코더의 attack·unclassified에는 ?가 반영됨)
  - LLM status가 ok가 아닌 영상(check_fail·refusal·error)은 결측. 평가에서 빼고 수를 보고한다
  - 부트스트랩: 영상 복원추출 10,000회, seed 2026, 백분위 구간 (bootstrap_test80_ci.py와 같은 방식)
  - 사전 기준(방법론 6장): F1 ≥ .70, LLM–정답지 κ의 CI가 사람–사람 κ의 CI와 겹침. 점추정으로 판정
  - Dirty: 사람–사람 α가 .667 미만이면 '탐색적'으로 표시한다(사람 신뢰도 미달, 방법론 4.6절)
"""
import argparse
import csv
import random
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "output" / "test80"
GOLD_DEFAULT = D / "test80_adjudication_AI입력금지.xlsx"
VIDEO_COMPARE = D / "test80_video_compare.csv"
SAMPLE = ROOT / "data" / "coding_sample_276.csv"
LLM_DIR = ROOT / "output" / "llm"

LABELS = ["P", "N", "D", "attack", "unclassified"]
CODER_COL = {"P": "has_P", "N": "has_N", "D": "has_D", "attack": "has_attack", "unclassified": "unclassified"}
CODERS = {"wonseok": "원석", "awon": "아원"}
B, SEED = 10_000, 2026
F1_MIN, ALPHA_MIN = 0.70, 0.667


# ---------- 읽기 ----------
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to01(v, where):
    s = str(v).strip() if v is not None else ""
    if s in ("1", "1.0", "0", "0.0"):
        return int(float(s))
    raise ValueError(f"{where}: 0/1이 아닌 값 {s!r}")


def sheet_rows(ws):
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if any(c not in (None, "") for c in r)]


def derive(p, n, d):
    return {"P": p, "N": n, "D": d, "attack": int(n or d), "unclassified": int(not (p or n or d))}


def load_gold(path, vcomp):
    wb = openpyxl.load_workbook(path, data_only=True)
    vsheet = sheet_rows(wb["영상_불일치"])
    usheet = sheet_rows(wb["의미단위"])
    adj = {}
    for r in vsheet:
        vid = str(r["id"]).strip()
        adj[vid] = derive(*(to01(r[f"정답 {c}"], f"영상_불일치 번호 {r['번호']} 정답 {c}") for c in "PND"))

    # 단위 시트와의 일관성: 조정 필요 행은 합의 코드, 일치 행은 코더 코드로 영상 라벨을 다시 만들어 비교
    codes, blank = {}, {}
    for r in usheet:
        vid = str(r["id"]).strip()
        if r.get("조정 필요") == "예":
            c = str(r.get("합의 코드(P/N/D/제외)") or "").strip()
            if not c:
                blank[vid] = blank.get(vid, 0) + 1
                continue
        else:
            c = str(r.get("원석 코드") or r.get("아원 코드") or "").strip()
        codes.setdefault(vid, set()).add(c[:1].upper() if c[:1].upper() in "PND" else "제외")

    gold, notes = {}, {}
    for v in vcomp:
        vid = v["id"]
        if vid in adj:
            gold[vid] = adj[vid]
            cs = codes.get(vid, set())
            from_units = derive(int("P" in cs), int("N" in cs), int("D" in cs))
            msg = []
            if blank.get(vid):
                msg.append(f"합의 코드 빈칸 {blank[vid]}")
            diff = [c for c in "PND" if from_units[c] != gold[vid][c]]
            if diff:
                msg.append("단위 시트와 다름: " + ",".join(diff))
            notes[vid] = ("조정", "; ".join(msg))
        else:
            a = {c: int(float(v[f"has_{c}_wonseok"])) for c in "PND"}
            b = {c: int(float(v[f"has_{c}_awon"])) for c in "PND"}
            if a != b or int(float(v["has_Q_wonseok"])) or int(float(v["has_Q_awon"])):
                raise SystemExit(f"조정 시트에 없는데 두 코더 라벨이 다르거나 ?가 있는 영상이 있음 (정답지 누락)")
            gold[vid] = derive(a["P"], a["N"], a["D"])
            notes[vid] = ("일치", "")
    extra = set(adj) - {v["id"] for v in vcomp}
    if extra:
        raise SystemExit(f"조정 시트에 테스트 80개가 아닌 영상 {len(extra)}개")
    return gold, notes


def load_llm(tag):
    rows = read_csv(LLM_DIR / f"llm_videos_{tag}.csv")
    llm, status, models, shas = {}, {}, set(), set()
    for r in rows:
        status[r["id"]] = r["status"]
        models.add(r.get("model", ""))
        shas.add(r.get("prompt_sha", ""))
        if r["status"] == "ok":
            llm[r["id"]] = derive(int(r["has_P"]), int(r["has_N"]), int(r["has_D"]))
    return llm, status, models - {""}, shas - {""}


# ---------- 지표 ----------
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


def prf(gold, pred, w=None):
    w = w or [1.0] * len(gold)
    tp = sum(wi for g, p, wi in zip(gold, pred, w) if g and p)
    fp = sum(wi for g, p, wi in zip(gold, pred, w) if not g and p)
    fn = sum(wi for g, p, wi in zip(gold, pred, w) if g and not p)
    tn = sum(wi for g, p, wi in zip(gold, pred, w) if not g and not p)
    tot = tp + fp + fn + tn
    prec = tp / (tp + fp) if tp + fp else float("nan")
    rec = tp / (tp + fn) if tp + fn else float("nan")
    f1 = 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else float("nan")
    return {"acc": (tp + tn) / tot, "prec": prec, "rec": rec, "f1": f1,
            "tp": tp, "fp": fp, "fn": fn, "tn": tn, "rate_gold": (tp + fn) / tot, "rate_llm": (tp + fp) / tot}


def pct(xs, q):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    i = q * (len(xs) - 1)
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def ci(fn, n, idx_sets):
    vals = [fn(idx) for idx in idx_sets]
    return pct(vals, .025), pct(vals, .975)


def r3(x):
    return "" if x != x else round(x, 3)


# ---------- main ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="test80")
    ap.add_argument("--gold", type=Path, default=GOLD_DEFAULT)
    args = ap.parse_args()

    vcomp = read_csv(VIDEO_COMPARE)
    assert len(vcomp) == 80, f"video_compare 영상 {len(vcomp)}개 (기대 80)"
    meta = {r["id"]: r for r in read_csv(SAMPLE)}
    gold, notes = load_gold(args.gold, vcomp)
    llm, status, models, shas = load_llm(args.tag)
    test_ids = {i for i, r in meta.items() if r["eval"] == "test"}
    if set(gold) != test_ids:
        raise SystemExit("정답지 영상이 coding_sample_276.csv의 테스트 80개와 다름")
    if set(status) != test_ids:
        raise SystemExit(f"LLM 결과 영상 {len(status)}개가 테스트 80개와 다름 (llm_classify.py run --set test 확인)")

    ids = sorted(i for i in test_ids if i in llm)
    n_missing = len(test_ids) - len(ids)
    n = len(ids)
    w = [float(meta[i]["test_weight"]) for i in ids]
    coder = {c: {v["id"]: v for v in vcomp} for c in CODERS}
    rng = random.Random(SEED)
    idx_sets = [[rng.randrange(n) for _ in range(n)] for _ in range(B)]

    def col(src, lab):
        return [src[i][lab] for i in ids]

    def ccol(c, lab):
        return [int(float(coder[c][i][f"{CODER_COL[lab]}_{c}"])) for i in ids]

    rows = []
    for lab in LABELS:
        g, p = col(gold, lab), col(llm, lab)
        a, b = ccol("wonseok", lab), ccol("awon", lab)
        m, mw = prf(g, p), prf(g, p, w)
        k_lg, a_lg = kappa_alpha(g, p)
        k_hh, a_hh = kappa_alpha(a, b)
        sub = lambda xs, idx: [xs[i] for i in idx]
        f1_ci = ci(lambda idx: prf(sub(g, idx), sub(p, idx))["f1"], n, idx_sets)
        k_lg_ci = ci(lambda idx: kappa_alpha(sub(g, idx), sub(p, idx))[0], n, idx_sets)
        k_hh_ci = ci(lambda idx: kappa_alpha(sub(a, idx), sub(b, idx))[0], n, idx_sets)
        wf1_ci = ci(lambda idx: prf(sub(g, idx), sub(p, idx), sub(w, idx))["f1"], n, idx_sets)
        diff_ci = ci(lambda idx: (lambda m_: m_["rate_gold"] - m_["rate_llm"])(prf(sub(g, idx), sub(p, idx), sub(w, idx))),
                     n, idx_sets)
        overlap = not (k_lg_ci[1] < k_hh_ci[0] or k_hh_ci[1] < k_lg_ci[0])
        exploratory = a_hh == a_hh and a_hh < ALPHA_MIN
        f1_ok = m["f1"] == m["f1"] and m["f1"] >= F1_MIN
        rows.append({
            "label": lab, "n_eval": n, "n_missing": n_missing,
            "rate_gold": r3(m["rate_gold"]), "rate_llm": r3(m["rate_llm"]),
            "tp": m["tp"], "fp": m["fp"], "fn": m["fn"], "tn": m["tn"],
            "accuracy": r3(m["acc"]), "precision": r3(m["prec"]), "recall": r3(m["rec"]),
            "f1": r3(m["f1"]), "f1_lo": r3(f1_ci[0]), "f1_hi": r3(f1_ci[1]),
            "kappa_llm_gold": r3(k_lg), "kappa_llm_gold_lo": r3(k_lg_ci[0]), "kappa_llm_gold_hi": r3(k_lg_ci[1]),
            "alpha_llm_gold": r3(a_lg),
            "kappa_llm_wonseok": r3(kappa_alpha(a, p)[0]), "kappa_llm_awon": r3(kappa_alpha(b, p)[0]),
            "kappa_human": r3(k_hh), "kappa_human_lo": r3(k_hh_ci[0]), "kappa_human_hi": r3(k_hh_ci[1]),
            "alpha_human": r3(a_hh),
            "w_accuracy": r3(mw["acc"]), "w_f1": r3(mw["f1"]), "w_f1_lo": r3(wf1_ci[0]), "w_f1_hi": r3(wf1_ci[1]),
            "w_rate_gold": r3(mw["rate_gold"]), "w_rate_llm": r3(mw["rate_llm"]),
            "w_rate_diff": r3(mw["rate_gold"] - mw["rate_llm"]), "w_rate_diff_lo": r3(diff_ci[0]),
            "w_rate_diff_hi": r3(diff_ci[1]),
            "f1_ge_70": "예" if f1_ok else "아니오",
            "kappa_ci_overlap": "예" if overlap else "아니오",
            "판정": ("탐색적(사람 α < .667)" if exploratory else
                    "충족" if f1_ok and overlap else "미달"),
        })

    D.mkdir(parents=True, exist_ok=True)
    with open(D / "test80_llm_eval.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)

    # 정당별 (칸 가중 포함률 차이, 점검용)
    prow = []
    for party in sorted({meta[i]["party"] for i in ids}):
        pi = [k for k, i in enumerate(ids) if meta[i]["party"] == party]
        prng = random.Random(SEED)
        psets = [[pi[prng.randrange(len(pi))] for _ in pi] for _ in range(2000)]
        for lab in LABELS:
            g, p = col(gold, lab), col(llm, lab)
            sub = lambda xs, idx: [xs[i] for i in idx]
            m = prf(sub(g, pi), sub(p, pi), sub(w, pi))
            lo, hi = ci(lambda idx: (lambda m_: m_["rate_gold"] - m_["rate_llm"])(prf(sub(g, idx), sub(p, idx), sub(w, idx))),
                        len(pi), psets)
            prow.append({"party": party, "label": lab, "n": len(pi), "w_rate_gold": r3(m["rate_gold"]),
                         "w_rate_llm": r3(m["rate_llm"]), "diff": r3(m["rate_gold"] - m["rate_llm"]),
                         "diff_lo": r3(lo), "diff_hi": r3(hi)})
    with open(D / "test80_llm_by_party.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.DictWriter(f, fieldnames=list(prow[0]))
        wr.writeheader()
        wr.writerows(prow)

    # 정답지 파일 (영상별)
    with open(D / "test80_gold_videos_AI입력금지.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["id", "period", "party", "gold_P", "gold_N", "gold_D", "출처", "일관성 점검"])
        for i in sorted(gold, key=lambda x: (meta[x]["period"], meta[x]["party"], x)):
            wr.writerow([i, meta[i]["period"], meta[i]["party"], gold[i]["P"], gold[i]["N"], gold[i]["D"], *notes[i]])

    # 오류 목록 (H&K Table 5 범주는 사람이 채움)
    units = {}
    upath = LLM_DIR / f"llm_units_{args.tag}.csv"
    if upath.exists():
        for u in read_csv(upath):
            units.setdefault(u["id"], []).append(f'[{u["code"]}] {u["quote"]} ({u["reason"]})')
    n_err = 0
    with open(D / "test80_llm_errors_AI입력금지.csv", "w", encoding="utf-8-sig", newline="") as f:
        wr = csv.writer(f)
        wr.writerow(["id", "period", "party", "gold_PND", "llm_PND", "다른 라벨", "LLM 의미 단위",
                     "오류 범주(B 정답지 오류/C 문서 문제/D 형식/E 의미·추론/F 기타)", "메모"])
        for i in sorted(test_ids, key=lambda x: (meta[x]["period"], meta[x]["party"], x)):
            gp = "".join(str(gold[i][c]) for c in "PND")
            if i not in llm:
                wr.writerow([i, meta[i]["period"], meta[i]["party"], gp, "결측", status[i], "", "", ""])
                n_err += 1
                continue
            diff = [c for c in "PND" if gold[i][c] != llm[i][c]]
            if diff:
                n_err += 1
                wr.writerow([i, meta[i]["period"], meta[i]["party"], gp, "".join(str(llm[i][c]) for c in "PND"),
                             ",".join(diff), "\n".join(units.get(i, [])), "", ""])

    # 요약 md
    exact = sum(all(gold[i][c] == llm[i][c] for c in "PND") for i in ids)
    def pattern(x):
        return "N+D" if x["N"] and x["D"] else "N만" if x["N"] else "D만" if x["D"] else "공격 없음"
    pats = ["N만", "D만", "N+D", "공격 없음"]
    cross = {(a, b): 0 for a in pats for b in pats}
    for i in ids:
        cross[(pattern(gold[i]), pattern(llm[i]))] += 1
    adj_ids = [i for i in test_ids if notes[i][0] == "조정"]
    side = []
    for c in "PND":
        dis = [i for i in adj_ids if int(float(coder["wonseok"][i][f"has_{c}_wonseok"])) != int(float(coder["awon"][i][f"has_{c}_awon"]))]
        if dis:
            ws_ = sum(gold[i][c] == int(float(coder["wonseok"][i][f"has_{c}_wonseok"])) for i in dis)
            side.append(f"| {c} | {len(dis)} | {ws_} ({ws_ / len(dis):.0%}) | {len(dis) - ws_} ({(len(dis) - ws_) / len(dis):.0%}) |")
        else:
            side.append(f"| {c} | 0 | – | – |")
    n_incons = sum(1 for i in adj_ids if notes[i][1])

    md = ["# 테스트 80개 LLM 평가 (자동 생성)", "",
          f"`scripts/evaluate_llm_test80.py --tag {args.tag}`. 정답지: `{args.gold.name}`.", "",
          f"- 평가 영상 {n}개, LLM 결측 {n_missing}개 (상태: " +
          ", ".join(f"{s} {sum(1 for v in status.values() if v == s)}" for s in sorted(set(status.values()))) + ")",
          f"- 모델: {', '.join(sorted(models)) or '기록 없음'} / prompt_sha: {', '.join(sorted(shas)) or '기록 없음'}" +
          ("  ⚠ 여러 설정이 섞여 있음" if len(models) > 1 or len(shas) > 1 else ""),
          f"- 정답지: 조정 영상 {len(adj_ids)}개 + 두 코더 일치 영상 {80 - len(adj_ids)}개. "
          f"조정 영상 중 단위 시트와 어긋나거나 빈칸이 있는 영상 {n_incons}개 (`test80_gold_videos_AI입력금지.csv`의 일관성 점검 열)",
          "", "## 라벨별 지표 (LLM–정답지)", "",
          "| 라벨 | 정답 비율 | LLM 비율 | F1 [95% CI] | κ LLM–정답 [CI] | κ 사람–사람 [CI] | α 사람 | κ LLM–원석 | κ LLM–아원 | 가중 F1 | 판정 |",
          "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['label']} | {r['rate_gold']} | {r['rate_llm']} | {r['f1']} [{r['f1_lo']}, {r['f1_hi']}] | "
                  f"{r['kappa_llm_gold']} [{r['kappa_llm_gold_lo']}, {r['kappa_llm_gold_hi']}] | "
                  f"{r['kappa_human']} [{r['kappa_human_lo']}, {r['kappa_human_hi']}] | {r['alpha_human']} | "
                  f"{r['kappa_llm_wonseok']} | {r['kappa_llm_awon']} | {r['w_f1']} | {r['판정']} |")
    md += ["", "판정 = F1 ≥ .70 이고 LLM–정답지 κ의 CI가 사람–사람 κ의 CI와 겹침 (방법론 6장). 사람 α가 .667 미만인 라벨은 탐색적.",
           "코더의 attack·unclassified에는 ?가 반영되어 있어(compare_pilot.py 정의) LLM–코더 κ는 참고용이다.", "",
           f"## 라벨 조합 완전 일치: {exact}/{n} ({exact / n:.1%})", "",
           "## 공격 유형 혼동표 (행 = 정답지, 열 = LLM)", "",
           "| 정답 \\ LLM | " + " | ".join(pats) + " |", "|---|" + "---|" * len(pats)]
    for a in pats:
        md.append(f"| {a} | " + " | ".join(str(cross[(a, b)]) for b in pats) + " |")
    md += ["", "## 조정 결과가 각 코더 판정과 같은 비율 (두 코더 라벨이 갈린 영상만, 방법론 4.4절)", "",
           "| 라벨 | 갈린 영상 | 원석과 같음 | 아원과 같음 |", "|---|---|---|---|", *side, "",
           f"## 오류 분석", "",
           f"LLM과 정답지가 다르거나 결측인 영상 {n_err}개 → `test80_llm_errors_AI입력금지.csv`. "
           "영상마다 '오류 범주'(H&K Table 5: B 정답지 오류 / C 문서 문제 / D 형식 불이행 / E 의미·추론 오류 / F 기타)를 채운다. "
           "B로 판정해도 성능은 고치기 전 정답지로 보고하고 B 비율을 따로 적는다(방법론 4.5절).", "",
           "정당별 포함률 차이(칸 가중, CI)는 `test80_llm_by_party.csv` (점검용, 검정력 부족).", ""]
    (D / "test80_llm_eval.md").write_text("\n".join(md), encoding="utf-8")

    print(f"평가 영상 {n}, 결측 {n_missing}, 조정 영상 {len(adj_ids)} (단위 시트와 어긋남·빈칸 {n_incons})")
    print(f"{'label':<13}{'F1':>7}{'κ LLM':>8}{'κ 사람':>8}{'α 사람':>8}  판정")
    for r in rows:
        print(f"{r['label']:<13}{str(r['f1']):>7}{str(r['kappa_llm_gold']):>8}{str(r['kappa_human']):>8}"
              f"{str(r['alpha_human']):>8}  {r['판정']}")
    print(f"라벨 조합 완전 일치 {exact}/{n}, 오류 목록 {n_err}개")
    print("출력: output/test80/test80_llm_eval.csv, .md, test80_llm_by_party.csv, "
          "test80_gold_videos_AI입력금지.csv, test80_llm_errors_AI입력금지.csv")


if __name__ == "__main__":
    main()
