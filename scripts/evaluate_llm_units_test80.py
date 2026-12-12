"""테스트 80개: 의미 단위 수준 평가 (방법론_LLM_메시지분류.md 3.1·4.5절 '의미 단위 수준 평가', 6장 구성비 기준)

영상 단위 평가(evaluate_llm_test80.py)와 따로, LLM이 의미 단위를 제대로 뽑고 코드를 맞게 붙였는지 본다.
의미 단위 구성비를 지표로 쓰려면 필요한 검증이다.

입력
  정답 단위 : output/test80/test80_adjudication_AI입력금지.xlsx '의미단위' 시트 (조정 대상 영상)
              + 조정 대상이 아닌 영상은 원석 코딩 시트의 단위 (두 코더의 라벨·단위 코드가 모두 일치한 영상)
  코더 단위 : data/coding/test80/coding_test80_{wonseok,awon}_AI입력금지.xlsx (compare_pilot.read_sheet로 읽음)
  LLM 단위  : output/llm/llm_units_<tag>.csv, 상태 output/llm/llm_videos_<tag>.csv
  정당      : data/coding_sample_276.csv

정답 단위 만들기
  - 조정 대상 영상: 의미단위 시트의 행마다
      '조정 필요' = 예 → 합의 코드(P/N/D/제외). 표현은 합의 표현, 비어 있으면 원석 표현, 그다음 아원 표현. 제외·빈칸은 버림
      '조정 필요' 빈칸 → 코더 코드. 표현은 '(겹치는 단위)'가 붙지 않은 쪽
  - 조정 대상이 아닌 영상: 원석 단위(P/N/D). 이 영상들은 두 코더의 코드가 같으므로 코드는 같고, 나누는 방식만 원석 기준
  - 한 영상 안에서 공백·문장부호를 뺀 표현이 같은 단위는 1개로 합침

짝짓기 (compare_pilot.py와 같은 규칙)
  공백·문장부호를 뺀 문자열이 한쪽에 포함되거나 difflib 유사도 ≥ 0.5이면 같은 단위. 유사도 높은 순으로 1:1
  민감도: 포함 관계만 인정(contain_only), 유사도 0.7 이상(sim70)

지표
  - 단위 추출: 정밀도 = 짝 맞은 LLM 단위 / LLM 단위, 재현율 = 짝 맞은 정답 단위 / 정답 단위, F1
  - 코드까지 맞음: 짝이 맞고 코드도 같은 단위로 다시 계산한 F1 (단위 + 코드 F1)
  - 짝 맞은 단위의 코드 일치율·Cohen κ (P/N/D 3범주), 혼동표
  - 구성비 오차: 영상별 |정답 구성비 − LLM 구성비| 평균(P·N·D), 정당별 합산 구성비 차이
  - 같은 지표를 사람–사람(원석 vs 아원), LLM–원석, LLM–아원으로도 계산 (정답지가 아원 쪽으로 기운 점 고려)
  - 부트스트랩: 영상 복원추출 10,000회, seed 2026, 백분위 95% CI
  - 사전 기준(방법론 6장 표): 단위 추출 F1 ≥ .70, 짝 맞은 단위 코드 κ 보고

출력 (집계만, 영상 ID·원문 없음)
  output/test80/test80_llm_units_eval.csv  비교쌍 × 짝짓기 규칙별 지표와 CI
  output/test80/test80_llm_units_eval.md   요약 (지표 표, 혼동표, 구성비 오차, 정당별 구성비)

실행 : python -I scripts/evaluate_llm_units_test80.py [--tag test80] [--gold 경로] [--coder-dir 경로]
       정답지·코더 시트(_AI입력금지)를 읽으므로 사용자 터미널에서 실행한다 (CLAUDE.md 5장)
"""
import argparse
import csv
import random
import re
import sys
from collections import Counter
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from compare_pilot import read_sheet  # noqa: E402

D = ROOT / "output" / "test80"
GOLD_DEFAULT = D / "test80_adjudication_AI입력금지.xlsx"
CODER_DIR_DEFAULT = ROOT / "data" / "coding" / "test80"
LLM_DIR = ROOT / "output" / "llm"
SAMPLE = ROOT / "data" / "coding_sample_276.csv"
CODES = ["P", "N", "D"]
B, SEED = 10_000, 2026
F1_MIN = 0.70
PREFIX = "(겹치는 단위)"
RULES = {"default": ("포함 또는 유사도 ≥ .5", 0.5, False),
         "contain_only": ("포함 관계만", None, True),
         "sim70": ("포함 또는 유사도 ≥ .7", 0.7, False)}


def norm(s):
    return re.sub(r"[\s\W_]+", "", s or "")


def code1(v):
    s = str(v).strip() if v is not None else ""
    return s[:1].upper() if s else ""


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sheet_rows(ws):
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h).strip() if h is not None else "" for h in rows[0]]
    return [dict(zip(head, r)) for r in rows[1:] if any(c not in (None, "") for c in r)]


def dedup(units):
    seen, out = set(), []
    for q, c in units:
        k = (norm(q), c)
        if k[0] and k not in seen:
            seen.add(k)
            out.append((q, c))
    return out


# ---------- 읽기 ----------
def load_coders(coder_dir):
    out = {}
    for c in ("wonseok", "awon"):
        data = read_sheet(Path(coder_dir) / f"coding_test80_{c}_AI입력금지.xlsx", 80)
        out[c] = {vid: dedup([(u["quote"], u["code"]) for u in v["units"] if u["quote"] and u["code"] in CODES])
                  for vid, v in data.items()}
    return out


def load_gold(path, coders):
    wb = openpyxl.load_workbook(path, data_only=True)
    adj_ids = {str(r["id"]).strip() for r in sheet_rows(wb["영상_불일치"])}
    urows = sheet_rows(wb["의미단위"])
    adj_ids |= {str(r["id"]).strip() for r in urows}
    gold, stats = {}, Counter()
    for r in urows:
        vid = str(r["id"]).strip()
        gold.setdefault(vid, [])
        qw, qa = str(r.get("원석 표현") or "").strip(), str(r.get("아원 표현") or "").strip()
        if r.get("조정 필요") == "예":
            c = code1(r.get("합의 코드(P/N/D/제외)"))
            if c not in CODES:
                stats["blank" if not c else "excluded"] += 1
                continue
            q = str(r.get("합의 표현") or "").strip() or (qw if not qw.startswith(PREFIX) else "") or qa
            stats["adjudicated"] += 1
        else:
            c = code1(r.get("원석 코드")) or code1(r.get("아원 코드"))
            if c not in CODES:
                stats["agreed_nonPND"] += 1
                continue
            q = qw if qw and not qw.startswith(PREFIX) else qa
            stats["agreed"] += 1
        q = q.removeprefix(PREFIX).strip()
        if q:
            gold[vid].append((q, c))
    for vid in coders["wonseok"]:
        if vid not in adj_ids:
            gold[vid] = list(coders["wonseok"][vid])
            stats["from_coder_sheet"] += len(gold[vid])
    gold = {vid: dedup(us) for vid, us in gold.items()}
    return gold, adj_ids, stats


def load_llm(tag):
    status = {r["id"]: r["status"] for r in read_csv(LLM_DIR / f"llm_videos_{tag}.csv")}
    units = {vid: [] for vid, s in status.items() if s == "ok"}
    for r in read_csv(LLM_DIR / f"llm_units_{tag}.csv"):
        if r["id"] in units and r["code"] in CODES:
            units[r["id"]].append((r["quote"], r["code"]))
    return {vid: dedup(us) for vid, us in units.items()}, status


# ---------- 짝짓기·지표 ----------
def match(ua, ub, thr, contain_only):
    pairs = []
    for i, (x, _) in enumerate(ua):
        for j, (y, _) in enumerate(ub):
            nx, ny = norm(x), norm(y)
            if not nx or not ny:
                continue
            if nx in ny or ny in nx:
                pairs.append((1.0, i, j))
            elif not contain_only:
                s = SequenceMatcher(None, nx, ny).ratio()
                if s >= thr:
                    pairs.append((s, i, j))
    pairs.sort(reverse=True)
    ua_used, ub_used, out = set(), set(), []
    for s, i, j in pairs:
        if i not in ua_used and j not in ub_used:
            ua_used.add(i), ub_used.add(j)
            out.append((ua[i][1], ub[j][1]))
    return out


def per_video(ref, pred, ids, thr, contain_only):
    """영상별 집계: (정답 단위 수, 예측 단위 수, 짝 수, 코드까지 맞은 짝 수, 짝 코드 목록)"""
    out = {}
    for vid in ids:
        r, p = ref.get(vid, []), pred.get(vid, [])
        m = match(r, p, thr, contain_only)
        out[vid] = (len(r), len(p), len(m), sum(a == b for a, b in m), m)
    return out


def kappa(pairs):
    n = len(pairs)
    if n == 0:
        return float("nan")
    po = sum(a == b for a, b in pairs) / n
    ca, cb = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    pe = sum(ca[c] * cb[c] for c in CODES) / n ** 2
    return (po - pe) / (1 - pe) if pe < 1 else float("nan")


def metrics(pv, ids):
    nr = sum(pv[v][0] for v in ids)
    npred = sum(pv[v][1] for v in ids)
    nm = sum(pv[v][2] for v in ids)
    nmc = sum(pv[v][3] for v in ids)
    pairs = [x for v in ids for x in pv[v][4]]
    prec = nm / npred if npred else float("nan")
    rec = nm / nr if nr else float("nan")
    f1 = 2 * nm / (nr + npred) if nr + npred else float("nan")
    f1c = 2 * nmc / (nr + npred) if nr + npred else float("nan")
    return {"n_ref": nr, "n_pred": npred, "n_match": nm, "prec": prec, "rec": rec, "f1": f1,
            "f1_code": f1c, "code_agree": nmc / nm if nm else float("nan"), "kappa": kappa(pairs)}


def pct(xs, q):
    xs = sorted(x for x in xs if x == x)
    if not xs:
        return float("nan")
    i = q * (len(xs) - 1)
    lo, hi = int(i), min(int(i) + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def boot(pv, ids, keys):
    rng = random.Random(SEED)
    vals = {k: [] for k in keys}
    for _ in range(B):
        s = [ids[rng.randrange(len(ids))] for _ in ids]
        m = metrics(pv, s)
        for k in keys:
            vals[k].append(m[k])
    return {k: (pct(v, .025), pct(v, .975)) for k, v in vals.items()}


def shares(units):
    c = Counter(x for _, x in units)
    n = sum(c.values())
    return {k: c[k] / n for k in CODES} if n else None


def r3(x):
    return "" if x != x else f"{x:.3f}"


def ci_txt(lo, hi):
    return "" if lo != lo else f"[{lo:.3f}, {hi:.3f}]"


def md_tbl(head, rows):
    return ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows]


# ---------- 묶음 vs 놓침 (집계만) ----------
def inside(a, b):
    """a 표현이 b 표현 안에 들어 있나 (compare_pilot.py의 '나눔 차이' 판정과 같은 기준)"""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return False
    return na in nb or SequenceMatcher(None, na, nb).find_longest_match().size >= max(8, len(na) // 2)


def granularity(ref, pred, ids):
    """짝 안 맞은 기준 단위를 '비교 쪽 단위 안에 포함(묶음)'과 '완전히 놓침'으로 나누고,
    비교 쪽 단위 하나가 기준 단위 몇 개를 덮는지 센다"""
    c = Counter()
    cover = Counter()
    for vid in ids:
        r, p = ref.get(vid, []), pred.get(vid, [])
        m_idx = match_idx(r, p)
        mr, mp = {i for i, _ in m_idx}, {j for _, j in m_idx}
        for i, (q, code) in enumerate(r):
            if i in mr:
                c["ref_matched"] += 1
            elif any(inside(q, pq) for pq, _ in p):
                c["ref_merged"] += 1
                c[f"ref_merged_{code}"] += 1
            else:
                c["ref_missed"] += 1
                c[f"ref_missed_{code}"] += 1
        for j, (pq, _) in enumerate(p):
            k = sum(1 for q, _ in r if inside(q, pq))
            cover[min(k, 3)] += 1
            if j not in mp:
                c["pred_unmatched"] += 1
                if any(inside(pq, q) for q, _ in r):
                    c["pred_split"] += 1      # 비교 단위가 기준 단위의 일부 (더 잘게 나눔)
                else:
                    c["pred_extra"] += 1      # 기준에 없는 단위
    return c, cover


def match_idx(ua, ub, thr=0.5):
    pairs = []
    for i, (x, _) in enumerate(ua):
        for j, (y, _) in enumerate(ub):
            nx, ny = norm(x), norm(y)
            if not nx or not ny:
                continue
            if nx in ny or ny in nx:
                pairs.append((1.0, i, j))
            else:
                s = SequenceMatcher(None, nx, ny).ratio()
                if s >= thr:
                    pairs.append((s, i, j))
    pairs.sort(reverse=True)
    ua_used, ub_used, out = set(), set(), []
    for s, i, j in pairs:
        if i not in ua_used and j not in ub_used:
            ua_used.add(i), ub_used.add(j)
            out.append((i, j))
    return out


def granularity_section(gold, llm, ids):
    md = ["## 5. 묶음 vs 놓침 (짝 안 맞은 단위가 어디로 갔나, 기본 짝짓기)", "",
          "- 묶음 = 짝 안 맞은 정답 단위가 LLM의 다른 단위 안에 들어 있음 (LLM이 여러 단위를 하나로 묶음)",
          "- 놓침 = 어느 LLM 단위에도 들어 있지 않음 (LLM이 그 표현을 단위로 잡지 않음)",
          "- '들어 있음' = 공백·문장부호를 뺀 표현이 포함되거나, 공통 부분 문자열이 max(8자, 표현 길이의 절반) 이상", ""]
    c, cover = granularity(gold, llm, ids)
    n = c["ref_matched"] + c["ref_merged"] + c["ref_missed"]
    pctf = lambda x: f"{x} ({100 * x / n:.1f}%)" if n else str(x)
    md += md_tbl(["정답 단위", "짝 맞음", "묶음", "놓침"], [[n, pctf(c["ref_matched"]), pctf(c["ref_merged"]), pctf(c["ref_missed"])]])
    md += ["", "코드별 (묶음 / 놓침):"]
    md += md_tbl(["코드", "묶음", "놓침"], [[k, c[f"ref_merged_{k}"], c[f"ref_missed_{k}"]] for k in CODES])
    np_ = sum(cover.values())
    md += ["", f"LLM 단위 {np_}개가 덮는 정답 단위 수: "
           + ", ".join(f"{'3개 이상' if k == 3 else f'{k}개'} {cover[k]}" for k in range(4)),
           f"짝 안 맞은 LLM 단위 {c['pred_unmatched']}개: 정답 단위의 일부 {c['pred_split']}, 정답에 없는 단위 {c['pred_extra']}", ""]
    return md


# ---------- 실행 ----------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="test80")
    ap.add_argument("--gold", default=str(GOLD_DEFAULT))
    ap.add_argument("--coder-dir", default=str(CODER_DIR_DEFAULT))
    ap.add_argument("--sample", default=str(SAMPLE))
    ap.add_argument("--out", default=str(D))
    args = ap.parse_args()

    coders = load_coders(args.coder_dir)
    gold, adj_ids, gstats = load_gold(args.gold, coders)
    llm, status = load_llm(args.tag)
    ids_all = sorted(coders["wonseok"])
    assert set(ids_all) == set(coders["awon"]) and len(ids_all) == 80, "두 코더 시트의 영상이 다름"
    assert adj_ids <= set(ids_all), "정답지에 테스트 80개가 아닌 영상이 있음"
    ids_ok = [v for v in ids_all if status.get(v) == "ok"]
    party = {r["id"]: r["party"] for r in read_csv(args.sample)}

    comps = {  # 이름: (기준, 비교, 영상 범위, 설명)
        "llm_vs_gold": (gold, llm, ids_ok, "LLM – 정답지"),
        "llm_vs_wonseok": (coders["wonseok"], llm, ids_ok, "LLM – 원석"),
        "llm_vs_awon": (coders["awon"], llm, ids_ok, "LLM – 아원"),
        "wonseok_vs_awon": (coders["wonseok"], coders["awon"], ids_all, "원석 – 아원 (사람–사람)"),
    }
    keys = ["prec", "rec", "f1", "f1_code", "code_agree", "kappa"]
    rows, pv_main = [], {}
    for rule, (rlab, thr, co) in RULES.items():
        for name, (ref, pred, ids, lab) in comps.items():
            pv = per_video(ref, pred, ids, thr, co)
            m = metrics(pv, ids)
            ci = boot(pv, ids, keys) if rule == "default" else {k: (float("nan"),) * 2 for k in keys}
            if rule == "default":
                pv_main[name] = pv
            row = {"rule": rule, "rule_desc": rlab, "comparison": name, "desc": lab, "n_videos": len(ids),
                   "n_ref_units": m["n_ref"], "n_pred_units": m["n_pred"], "n_matched": m["n_match"]}
            for k in keys:
                row[k] = r3(m[k])
                row[f"{k}_lo"], row[f"{k}_hi"] = r3(ci[k][0]), r3(ci[k][1])
            if name == "llm_vs_gold":
                row["meets_f1_070"] = "" if m["f1"] != m["f1"] else ("충족" if m["f1"] >= F1_MIN else "미달")
            rows.append(row)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with open(out / "test80_llm_units_eval.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # 혼동표 (정답 코드 × LLM 코드, 짝 맞은 단위)
    conf = Counter(x for v in ids_ok for x in pv_main["llm_vs_gold"][v][4])

    # 구성비 오차: 정답·LLM 모두 단위가 있는 영상
    errs = {k: [] for k in CODES}
    n_both = n_gold_only = n_llm_only = 0
    for v in ids_ok:
        g, l = shares(gold.get(v, [])), shares(llm.get(v, []))
        if g and l:
            n_both += 1
            for k in CODES:
                errs[k].append(abs(g[k] - l[k]))
        elif g:
            n_gold_only += 1
        elif l:
            n_llm_only += 1
    mae = {k: sum(e) / len(e) if e else float("nan") for k, e in errs.items()}

    # 정당별 합산 구성비 (정답 vs LLM)
    by_party = []
    for p in sorted({party.get(v, "") for v in ids_ok}):
        pv_ids = [v for v in ids_ok if party.get(v) == p]
        g = shares([u for v in pv_ids for u in gold.get(v, [])])
        l = shares([u for v in pv_ids for u in llm.get(v, [])])
        if g and l:
            by_party.append([p, len(pv_ids), sum(len(gold.get(v, [])) for v in pv_ids), sum(len(llm.get(v, [])) for v in pv_ids)]
                            + [f"{100 * g[k]:.1f} / {100 * l[k]:.1f} ({100 * (l[k] - g[k]):+.1f})" for k in CODES])
    g_all = shares([u for v in ids_ok for u in gold.get(v, [])])
    l_all = shares([u for v in ids_ok for u in llm.get(v, [])])

    main_rows = [r for r in rows if r["rule"] == "default"]
    md = ["# 테스트 80: 의미 단위 수준 평가", "",
          f"`scripts/evaluate_llm_units_test80.py --tag {args.tag}`로 생성. 집계만 담음(영상 ID·원문 없음).", "",
          f"- 영상: 80개 중 LLM status ok {len(ids_ok)}개 (LLM 비교의 범위). 사람–사람은 80개",
          f"- 정답 단위: 조정 대상 영상 {len(adj_ids)}개는 조정 시트(합의 {gstats['adjudicated']}행, 일치 {gstats['agreed']}행, "
          f"제외 {gstats['excluded']}행, 합의 코드 빈칸 {gstats['blank']}행), 나머지 영상은 원석 단위 {gstats['from_coder_sheet']}개",
          "- 짝짓기: 공백·문장부호를 뺀 표현이 한쪽에 포함되거나 유사도 ≥ .5 (compare_pilot.py와 같음), 1:1",
          f"- 사전 기준(방법론 6장): 단위 추출 F1 ≥ {F1_MIN:.2f}, 짝 맞은 단위의 코드 κ 보고", "",
          "## 1. 단위 추출과 코드 (기본 짝짓기, 95% 부트스트랩 CI)", ""]
    md += md_tbl(["비교", "기준 단위", "비교 단위", "짝", "정밀도", "재현율", "단위 F1", "단위+코드 F1", "코드 일치율", "코드 κ"],
                 [[r["desc"], r["n_ref_units"], r["n_pred_units"], r["n_matched"], r["prec"], r["rec"],
                   f"{r['f1']} {ci_txt(float(r['f1_lo'] or 'nan'), float(r['f1_hi'] or 'nan'))}",
                   r["f1_code"], r["code_agree"],
                   f"{r['kappa']} {ci_txt(float(r['kappa_lo'] or 'nan'), float(r['kappa_hi'] or 'nan'))}"] for r in main_rows])
    g0 = next(r for r in main_rows if r["comparison"] == "llm_vs_gold")
    md += ["", f"**판정 (LLM – 정답지 단위 F1 ≥ {F1_MIN:.2f}): {g0.get('meets_f1_070', '')}**", "",
           "- 정밀도 = LLM 단위 중 정답에도 있는 비율, 재현율 = 정답 단위 중 LLM이 잡은 비율. '기준'은 LLM 비교에서 정답(또는 코더), 사람–사람에서는 원석",
           "- 정답 단위는 조정 대상이 아닌 영상에서 원석의 나누는 방식을 따르므로, 사람–사람 F1과 함께 읽어야 함", "",
           "## 2. 짝짓기 규칙 민감도 (단위 F1 / 단위+코드 F1)", ""]
    md += md_tbl(["비교"] + [RULES[k][0] for k in RULES],
                 [[comps[n][3]] + [f"{r['f1']} / {r['f1_code']}" for k in RULES for r in rows
                                   if r["rule"] == k and r["comparison"] == n] for n in comps])
    md += ["", "## 3. 혼동표: 짝 맞은 단위의 정답 코드(행) × LLM 코드(열)", ""]
    md += md_tbl(["정답 \\ LLM"] + CODES, [[a] + [conf[(a, b)] for b in CODES] for a in CODES])
    md += ["", "## 4. 구성비 오차", "",
           f"- 정답·LLM 모두 단위가 있는 영상 {n_both}개의 영상별 |정답 구성비 − LLM 구성비| 평균: "
           + ", ".join(f"{k} {100 * mae[k]:.1f}%p" for k in CODES),
           f"- 정답에만 단위가 있는 영상 {n_gold_only}개, LLM에만 있는 영상 {n_llm_only}개 (구성비를 비교할 수 없음)",
           "- 전체 합산 구성비 (정답 / LLM): " + (", ".join(f"{k} {100 * g_all[k]:.1f} / {100 * l_all[k]:.1f}" for k in CODES)
                                          if g_all and l_all else "계산 불가"), "",
           "정당별 합산 구성비 (정답 % / LLM % (차이 %p)). 칸이 12~20개 영상이라 점검용", ""]
    md += md_tbl(["정당", "영상", "정답 단위", "LLM 단위", "P", "N", "D (탐색)"], by_party)
    md += ["", "D는 사람 코더 간 영상 단위 α가 기준 미달이라 탐색적 (CLAUDE.md 3.4).", ""]
    md += granularity_section(gold, llm, ids_ok)
    md += ["### 참고: 사람끼리 (원석 단위 기준, 아원 단위 쪽)", ""]
    md += granularity_section(coders["wonseok"], coders["awon"], ids_all)[5:]
    (out / "test80_llm_units_eval.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    print(f"영상 {len(ids_all)} (LLM ok {len(ids_ok)}), 조정 대상 {len(adj_ids)}")
    for r in main_rows:
        print(f"{r['desc']:<22} 단위 F1 {r['f1']} [{r['f1_lo']}, {r['f1_hi']}]  단위+코드 F1 {r['f1_code']}  코드 κ {r['kappa']}")
    print(f"판정: {g0.get('meets_f1_070', '')}  저장: test80_llm_units_eval.csv, test80_llm_units_eval.md")


if __name__ == "__main__":
    main()
