"""선거 구간 LLM 분류 결과 점검·통합 (방법론_LLM_메시지분류.md 4.5·5장)

여러 계정·묶음으로 나눠 돌린 raw_*.jsonl을 하나로 합치고, 빠짐·중복·설정 차이를 점검한다.
원본은 raw jsonl이다. 분류 PC에서 만든 llm_videos_*/llm_units_* xlsx는 쓰지 않는다.

사용법
  python -I scripts/merge_llm_period.py
  python -I scripts/merge_llm_period.py --tags period1 period2 period3 q01 q02 ...   (기본: period1~3 + q01~q13)

입력   output/llm/raw_<tag>.jsonl
출력   output/llm/llm_videos_period_all.csv   영상 3,520행 (export와 같은 열 + tag·account·eval·sens_d30)
       output/llm/llm_units_period_all.csv    의미 단위 (ok 영상만)
       output/llm/period_all_check.md          점검 보고 (부록용)
       output/llm/period_all_check_fail.csv    check_fail·error 영상 목록 (id, 정당, 구간, 문제 종류. 분류 내용 없음)

같은 영상의 기록이 여러 개면: ok가 있으면 가장 늦게 끝난 ok, 없으면 가장 늦게 끝난 기록을 쓴다.
점검 ①~④는 지금 코퍼스와 지금 점검 함수로 다시 돌린다.
  - raw가 check_fail인데 지금 점검을 통과하면 status = ok로 되살리고 status_raw·recovered 열에 남긴다.
    (2026-12-08: 제목 일부가 자모 분리형(NFD)이라 LLM이 완성형으로 옮긴 인용이 ①에 걸린 67개.
     llm_classify.norm_ws에 NFC 정규화를 넣은 뒤 다시 점검. LLM 출력은 바꾸지 않음)
  - raw가 ok인데 지금 점검에 걸리면 보고서에 적는다(코퍼스가 분류 뒤 바뀌었는지 보는 용도).
계정은 이메일 해시 앞 8자만 남긴다 (이메일·마스킹 이메일은 출력하지 않음).
"""
import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm_classify as lc  # noqa: E402

ROOT = lc.ROOT
OUT = lc.OUT_DIR
DEFAULT_TAGS = ["period1", "period2", "period3"] + [f"q{k:02d}" for k in range(1, 14)]
EXPECTED_PROMPT, EXPECTED_CODEBOOK = "abf4d100", "fa4b9d37"
PARTIES = ["더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당"]


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tags", nargs="+", default=DEFAULT_TAGS)
    args = ap.parse_args()

    corpus = lc.load_corpus()
    periods = {p["period"]: p for p in lc.read_csv(lc.PERIODS)}
    expected = {i for i, r in corpus.items() if r["in_sample"]}

    # ---- 읽기 ----
    recs = defaultdict(list)
    per_tag = {}
    for tag in args.tags:
        path = OUT / f"raw_{tag}.jsonl"
        if not path.exists():
            sys.exit(f"{path.relative_to(ROOT)} 없음")
        n_line, n_bad, st = 0, 0, Counter()
        first, last = None, None
        for line in open(path, encoding="utf-8"):
            if not line.strip():
                continue
            n_line += 1
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                n_bad += 1
                continue
            rec["_tag"] = tag
            recs[rec["id"]].append(rec)
            st[rec["status"]] += 1
            t = rec.get("finished_at") or ""
            if t:
                first = min(first or t, t)
                last = max(last or t, t)
        per_tag[tag] = {"lines": n_line, "bad_json": n_bad, "status": st, "first": first, "last": last}

    # ---- 영상마다 한 기록 ----
    chosen, multi, multi_tag = {}, 0, 0
    for i, rs in recs.items():
        oks = [r for r in rs if r["status"] == "ok"]
        pool = oks or rs
        chosen[i] = max(pool, key=lambda r: r.get("finished_at") or "")
        if len(rs) > 1:
            multi += 1
            if len({r["_tag"] for r in rs}) > 1:
                multi_tag += 1

    got = set(chosen)
    missing = sorted(expected - got)
    extra = sorted(got - expected)

    # ---- 설정 일치 ----
    cfg = Counter()
    for r in chosen.values():
        cfg[(r["prompt_sha"][:8], r["codebook_sha"][:8], r.get("model") or "(없음)", r.get("effort"),
             r.get("backend"))] += 1
    acct = Counter((r["_tag"], ((r.get("account") or {}).get("email_sha256") or "")[:8]) for r in chosen.values())

    # ---- 점검 재실행 ----
    recheck_mismatch, recovered = [], set()
    for i, r in chosen.items():
        r["_status_raw"] = r["status"]
        if i not in corpus or r["status"] not in ("ok", "check_fail"):
            continue
        parsed = r.get("parsed") or {}
        if r["status"] == "check_fail" and not parsed.get("units") and not isinstance(parsed.get("units"), list):
            continue
        probs, _ = lc.check_output(parsed, corpus[i])
        if r["status"] == "check_fail" and not probs:
            r["status"] = "ok"
            recovered.add(i)
        elif r["status"] == "ok" and probs:
            recheck_mismatch.append((i, r["status"], "; ".join(probs)[:120]))

    # ---- 출력 행 ----
    unit_rows, video_rows, fail_rows = [], [], []
    for i in sorted(got & expected, key=lambda x: (corpus[x]["period"], corpus[x]["party"], corpus[x]["date"], x)):
        rec, r = chosen[i], corpus[i]
        ok = rec["status"] == "ok"
        parsed = rec.get("parsed") or {}
        units = parsed.get("units", []) if ok else []
        for k, u in enumerate(units, 1):
            unit_rows.append({"id": i, "party": r["party"], "period": r["period"], "unit_index": k,
                              "quote": u["quote"], "sources": ";".join(u["sources"]),
                              "ocr_only": int(u["sources"] == ["ocr"]), "code": u["code"],
                              "target": u["target"], "reason": u["reason"], "review": u["review"]})
        n = {c: sum(u["code"] == c for u in units) for c in "PND"}
        n_ocr_only = {c: sum(u["code"] == c and u["sources"] == ["ocr"] for u in units) for c in "PND"}
        sens = periods[r["period"]]["sens_start_d30"]
        problems = " | ".join(rec.get("problems") or [rec.get("error", "")] if not ok else [])
        video_rows.append({
            "id": i, "party": r["party"], "actor_name": r["actor_name"], "actor_type": r["actor_type"],
            "period": r["period"], "date": r["date"], "sens_d30": int(r["date"] >= sens),
            "eval": r["eval"], "ocr_available": int(bool((r["ocr_text"] or "").strip())),
            "status": rec["status"], "status_raw": rec["_status_raw"], "recovered": int(i in recovered),
            "n_units": len(units) if ok else "",
            "n_P": n["P"] if ok else "", "n_N": n["N"] if ok else "", "n_D": n["D"] if ok else "",
            "has_P": int(n["P"] > 0) if ok else "", "has_N": int(n["N"] > 0) if ok else "",
            "has_D": int(n["D"] > 0) if ok else "", "has_attack": int(n["N"] + n["D"] > 0) if ok else "",
            "unclassified": int(not units) if ok else "",
            # OCR에서만 나온 단위를 뺀 민감도용
            "has_P_noocr": int(n["P"] - n_ocr_only["P"] > 0) if ok else "",
            "has_N_noocr": int(n["N"] - n_ocr_only["N"] > 0) if ok else "",
            "has_D_noocr": int(n["D"] - n_ocr_only["D"] > 0) if ok else "",
            "n_review": sum(u["review"] for u in units) if ok else "",
            "unsure": parsed.get("unsure", "") if ok else "",
            "asr_problem": parsed.get("asr_problem", "") if ok else "",
            "dup_pairs": rec.get("dup_pairs", ""), "problems": problems,
            "tag": rec["_tag"], "account": ((rec.get("account") or {}).get("email_sha256") or "")[:8],
            "finished_at": rec.get("finished_at", ""), "model": rec.get("model", ""),
            "prompt_sha": rec["prompt_sha"][:8],
        })
        if not ok:
            kinds = sorted({p.split(" ")[0] for p in (rec.get("problems") or [])}) or [rec["status"]]
            fail_rows.append({"id": i, "party": r["party"], "period": r["period"], "status": rec["status"],
                              "problem_kinds": ";".join(kinds), "ocr_available": video_rows[-1]["ocr_available"],
                              "tag": rec["_tag"]})

    for name, rows in (("videos", video_rows), ("units", unit_rows)):
        p = OUT / f"llm_{name}_period_all.csv"
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print(f"{name} {len(rows)}행 → {p.relative_to(ROOT)}")
    p = OUT / "period_all_check_fail.csv"
    with open(p, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["id", "party", "period", "status", "problem_kinds", "ocr_available", "tag"])
        w.writeheader()
        w.writerows(fail_rows)

    # ---- 보고 ----
    vs = video_rows
    status_all = Counter(v["status"] for v in vs)
    raw_cell = defaultdict(Counter)
    for v in vs:
        raw_cell[(v["period"], v["party"])][v["status_raw"]] += 1
    cell = defaultdict(Counter)
    for v in vs:
        cell[(v["period"], v["party"])][v["status"]] += 1
    cell_rows = []
    for (pe, pa), c in sorted(cell.items(), key=lambda x: (x[0][0], PARTIES.index(x[0][1]))):
        tot = sum(c.values())
        nf = tot - c["ok"]
        rf = tot - raw_cell[(pe, pa)]["ok"]
        cell_rows.append([pe, pa, tot, c["ok"], nf, f"{nf / tot:.1%}", rf])
    fail_kind = Counter(k for f in fail_rows for k in f["problem_kinds"].split(";"))
    fail_ocr = sum(f["ocr_available"] for f in fail_rows)

    # 테스트 80: 이번 전체 분류와 12-06 테스트 실행의 LLM끼리 일치 (정답지와 무관, 재실행 안정성)
    stab = ""
    t80 = OUT / "llm_videos_test80.csv"
    if t80.exists():
        old = {r["id"]: r for r in lc.read_csv(t80) if r["status"] == "ok"}
        new = {v["id"]: v for v in vs if v["status"] == "ok" and v["id"] in old}
        rows = []
        for col in ("has_P", "has_N", "has_D", "unclassified"):
            same = sum(str(new[i][col]) == old[i][col] for i in new)
            rows.append([col, len(new), same, f"{same / len(new):.3f}" if new else ""])
        combo = sum(all(str(new[i][c]) == old[i][c] for c in ("has_P", "has_N", "has_D")) for i in new)
        rows.append(["P·N·D 조합", len(new), combo, f"{combo / len(new):.3f}" if new else ""])
        stab = ("\n## 재실행 안정성 (테스트 80 영상, LLM 12-06 실행 vs 이번 실행)\n\n"
                "정답지와 비교한 것이 아니라 같은 프롬프트로 두 번 돌린 LLM 결과끼리의 일치율이다.\n\n"
                + md_table(["지표", "영상", "같음", "일치율"], rows) + "\n")

    acc_rows = [[t, a, n] for (t, a), n in sorted(acct.items())]
    tag_rows = [[t, d["lines"], d["bad_json"], ", ".join(f"{k} {v}" for k, v in sorted(d["status"].items())),
                 (d["first"] or "")[:16], (d["last"] or "")[:16]] for t, d in per_tag.items()]
    cfg_rows = [[*k, n] for k, n in cfg.most_common()]
    cfg_ok = all(k[0] == EXPECTED_PROMPT and k[1] == EXPECTED_CODEBOOK for k in cfg)

    report = f"""# 선거 구간 LLM 분류 점검 (자동 생성)

- 만든 때: {datetime.now():%Y-%m-%d %H:%M}, `scripts/merge_llm_period.py`
- 입력: {", ".join(f"raw_{t}.jsonl" for t in args.tags)}
- 대상(선거 구간 영상, in_sample): {len(expected):,}개 / 기록이 있는 영상 {len(got & expected):,}개
- **빠진 영상 {len(missing)}개**, 대상 밖 영상 {len(extra)}개 (통합에서 뺌)
- 기록이 2개 이상인 영상 {multi}개 (그중 다른 묶음에 걸친 것 {multi_tag}개). ok가 있으면 가장 늦은 ok를 씀
- 설정: {"모두 prompt_sha " + EXPECTED_PROMPT + " / codebook_sha " + EXPECTED_CODEBOOK if cfg_ok else "**기대와 다른 해시가 있음**"}
- **점검 재실행으로 되살린 영상 {len(recovered)}개**: raw는 check_fail(① quote가 원문에 없음)이었으나, 원인이 LLM이 아니라
  코퍼스 제목의 자모 분리형(NFD) 표기였다. 점검 함수에 NFC 정규화를 넣고 다시 점검해 모두 통과 → ok. LLM 출력은 그대로
- raw는 ok인데 지금 점검에 걸리는 영상: {len(recheck_mismatch)}개

## 영상 상태

{md_table(["상태", "영상"], [[k, v] for k, v in status_all.most_common()])}

ok가 아닌 영상은 결측으로 두고 포함률 분모에서 뺀다 (방법론 5장: 1번 다시 요청한 뒤에도 걸리면 결측).
남은 결측의 문제 종류(영상 기준, 중복 가능): {", ".join(f"{k} {v}" for k, v in fail_kind.most_common())}.
남은 결측 영상 중 OCR 있는 영상 {fail_ocr}개.

## 구간 × 정당별 결측

{md_table(["구간", "정당", "영상", "ok", "결측", "결측률", "되살리기 전 결측"], cell_rows)}

## 설정

{md_table(["prompt", "codebook", "model", "effort", "backend", "영상"], cfg_rows)}

## 묶음별 기록

{md_table(["tag", "줄", "JSON 오류", "상태", "처음 (UTC)", "끝 (UTC)"], tag_rows)}

## 묶음 × 계정 (이메일 해시 앞 8자, 쓴 기록 기준)

{md_table(["tag", "계정", "영상"], acc_rows)}
{stab}
"""
    if missing:
        report += "\n## 빠진 영상\n\n" + ", ".join(missing[:200]) + "\n"
    if recheck_mismatch:
        report += "\n## 점검 재실행 불일치\n\n" + md_table(["id", "raw status", "지금 점검"], recheck_mismatch[:50]) + "\n"
    (OUT / "period_all_check.md").write_text(report, encoding="utf-8")
    print(f"점검 보고 → {(OUT / 'period_all_check.md').relative_to(ROOT)}")
    print(f"대상 {len(expected)} / 기록 {len(got & expected)} / 빠짐 {len(missing)} / 대상 밖 {len(extra)} / 상태 {dict(status_all)}")


if __name__ == "__main__":
    main()
