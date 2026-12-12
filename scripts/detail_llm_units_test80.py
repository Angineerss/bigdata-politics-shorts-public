"""테스트 80: 정답 단위와 LLM 단위를 원문까지 나란히 보는 상세 목록 (사람이 직접 보는 용도)

evaluate_llm_units_test80.py 5절(묶음 vs 놓침)의 숫자 뒤에 있는 실제 사례를 본다.
정답지·코더 시트(_AI입력금지)의 원문이 들어가므로 **사용자 터미널에서만 실행**하고,
결과 파일도 이름에 _AI입력금지를 붙여 AI에 넣지 않는다 (CLAUDE.md 5장).

출력 : output/test80/test80_llm_units_detail_AI입력금지.xlsx
  - 정답단위 : 정답 단위마다 판정(짝 맞음 / 묶음 / 놓침), 짝이나 묶은 LLM 단위의 표현·코드, 코드 일치 여부
  - LLM단위  : LLM 단위마다 판정(짝 맞음 / 정답 단위의 일부 / 정답에 없음), 덮는 정답 단위 수, 이유(reason)
  - 영상요약 : 영상별 정답·LLM 단위 수, 판정별 개수, 코드별 개수, 유튜브 링크
  필터를 걸어 두었으니 엑셀에서 '판정 = 놓침', '정답 코드 = D' 처럼 골라 보면 된다
화면 : 판정별 개수만 출력 (원문은 화면에 찍지 않음)

실행 : python -I scripts/detail_llm_units_test80.py [--tag test80] [--gold 경로] [--coder-dir 경로]
"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
from evaluate_llm_units_test80 import (CODER_DIR_DEFAULT, GOLD_DEFAULT, LLM_DIR, SAMPLE, D,  # noqa: E402
                                       inside, load_coders, load_gold, match_idx, norm, read_csv)

FILL = {"놓침": "F8CBAD", "묶음": "FFF2CC", "짝 맞음": "E2EFDA", "정답에 없음": "F8CBAD", "정답 단위의 일부": "FFF2CC"}


def load_llm_full(tag):
    status = {r["id"]: r["status"] for r in read_csv(LLM_DIR / f"llm_videos_{tag}.csv")}
    units, seen = {}, set()
    for r in read_csv(LLM_DIR / f"llm_units_{tag}.csv"):
        if status.get(r["id"]) != "ok" or r["code"] not in "PND" or not r["code"]:
            continue
        k = (r["id"], norm(r["quote"]), r["code"])
        if not k[1] or k in seen:
            continue
        seen.add(k)
        units.setdefault(r["id"], []).append((r["quote"], r["code"], r.get("reason", ""), r.get("sources", "")))
    return units, status


def write(ws, head, rows, widths, judge_col):
    ws.append(head)
    for c in ws[1]:
        c.font = Font(bold=True)
    wrap = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(r)
        row = ws[ws.max_row]
        for c in row:
            c.alignment = wrap
        color = FILL.get(r[judge_col])
        if color:
            row[judge_col].fill = PatternFill("solid", fgColor=color)
    for i, w in enumerate(widths):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="test80")
    ap.add_argument("--gold", default=str(GOLD_DEFAULT))
    ap.add_argument("--coder-dir", default=str(CODER_DIR_DEFAULT))
    ap.add_argument("--out", default=str(D))
    args = ap.parse_args()

    coders = load_coders(args.coder_dir)
    gold, adj_ids, _ = load_gold(args.gold, coders)
    llm, status = load_llm_full(args.tag)
    meta = {r["id"]: r for r in read_csv(SAMPLE)}
    ids = sorted((v for v in coders["wonseok"] if status.get(v) == "ok"),
                 key=lambda v: (meta.get(v, {}).get("period", ""), meta.get(v, {}).get("party", ""), v))

    grows, lrows, vrows = [], [], []
    tot = Counter()
    for n, vid in enumerate(ids, 1):
        m = meta.get(vid, {})
        g = gold.get(vid, [])
        lf = llm.get(vid, [])
        l2 = [(q, c) for q, c, _, _ in lf]
        pairs = match_idx(g, l2)
        g2l = {i: j for i, j in pairs}
        l2g = {j: i for i, j in pairs}
        src = "조정" if vid in adj_ids else "일치(원석 단위)"
        cnt = Counter()
        for i, (q, c) in enumerate(g):
            if i in g2l:
                j = g2l[i]
                judge, lq, lc = "짝 맞음", l2[j][0], l2[j][1]
            else:
                hit = next((j for j, (lq_, _) in enumerate(l2) if inside(q, lq_)), None)
                judge = "묶음" if hit is not None else "놓침"
                lq, lc = (l2[hit][0], l2[hit][1]) if hit is not None else ("", "")
            same = "" if not lc else ("같음" if lc == c else "다름")
            cnt[judge] += 1
            cnt[f"gold_{c}"] += 1
            tot[("gold", judge, c)] += 1
            grows.append([n, vid, m.get("period", ""), m.get("party", ""), src, c, q, judge, lc, same, lq])
        for j, (q, c, reason, sources) in enumerate(lf):
            k = sum(1 for gq, _ in g if inside(gq, q))
            if j in l2g:
                judge = "짝 맞음"
                gq, gc = g[l2g[j]]
            elif any(inside(q, gq_) for gq_, _ in g):
                judge = "정답 단위의 일부"
                gq, gc = next((gq_, gc_) for gq_, gc_ in g if inside(q, gq_))
            else:
                judge, gq, gc = "정답에 없음", "", ""
            cnt[f"llm_{c}"] += 1
            tot[("llm", judge, c)] += 1
            lrows.append([n, vid, m.get("period", ""), m.get("party", ""), c, q, judge, k, gc, gq, reason, sources])
        vrows.append([n, vid, m.get("period", ""), m.get("party", ""), src, len(g), len(lf),
                      cnt["짝 맞음"], cnt["묶음"], cnt["놓침"],
                      *(cnt[f"gold_{c}"] for c in "PND"), *(cnt[f"llm_{c}"] for c in "PND"),
                      f"https://youtube.com/shorts/{vid}"])

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "정답단위"
    write(ws, ["번호", "id", "구간", "정당", "정답 출처", "정답 코드", "정답 표현", "판정", "LLM 코드", "코드 일치", "LLM 표현 (짝 또는 묶은 단위)"],
          grows, [6, 14, 5, 12, 12, 8, 50, 9, 8, 8, 50], judge_col=7)
    write(wb.create_sheet("LLM단위"),
          ["번호", "id", "구간", "정당", "LLM 코드", "LLM 표현", "판정", "덮는 정답 단위 수", "정답 코드", "정답 표현 (짝 또는 포함한 단위)", "LLM 이유", "출처"],
          lrows, [6, 14, 5, 12, 8, 50, 14, 9, 8, 50, 40, 10], judge_col=6)
    write(wb.create_sheet("영상요약"),
          ["번호", "id", "구간", "정당", "정답 출처", "정답 단위", "LLM 단위", "짝 맞음", "묶음", "놓침",
           "정답 P", "정답 N", "정답 D", "LLM P", "LLM N", "LLM D", "링크"],
          vrows, [6, 14, 5, 12, 12, 8, 8, 8, 8, 8, 7, 7, 7, 7, 7, 7, 34], judge_col=4)
    out = Path(args.out) / "test80_llm_units_detail_AI입력금지.xlsx"
    wb.save(out)

    print(f"저장: {out}")
    print(f"영상 {len(ids)}개, 정답 단위 {len(grows)}개, LLM 단위 {len(lrows)}개")
    for side, judges in (("gold", ["짝 맞음", "묶음", "놓침"]), ("llm", ["짝 맞음", "정답 단위의 일부", "정답에 없음"])):
        print(("정답 단위" if side == "gold" else "LLM 단위") + " 판정 (P / N / D):")
        for j in judges:
            print(f"  {j:<10} " + " / ".join(str(tot[(side, j, c)]) for c in "PND"))


if __name__ == "__main__":
    main()
