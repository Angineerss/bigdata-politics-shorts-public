"""테스트 80 오류 목록에서 정답지(사람) 판정과 LLM 판정이 어떻게 다른지 집계한다.

입력 : output/test80/test80_llm_errors_AI입력금지.csv (evaluate_llm_test80.py가 만든 것)
출력 : 화면 = 집계표만 (영상 ID·원문·판단 이유 없음). Claude 세션에 붙여 넣어도 되는 범위
       --detail 을 주면 output/test80/test80_llm_errors_summary_AI입력금지.md 에 영상별 표도 쓴다
       (사람이 보는 용도. AI 입력 금지)
실행 : 사용자 터미널에서  python -I scripts/summarize_llm_errors_test80.py [--detail]
       이 스크립트는 Claude 세션에서 실행하지 않는다 (정답지 블라인드 유지)

라벨 패턴: P·N·D 각각 있음(1)/없음(0). gold_PND·llm_PND 열은 'PND' 순서의 0/1 문자열
"""
import argparse
import csv
from collections import Counter
from pathlib import Path

SRC = Path("output/test80/test80_llm_errors_AI입력금지.csv")
CAT_COL = "오류 범주(B 정답지 오류/C 문서 문제/D 형식/E 의미·추론/F 기타)"


def label(p):
    if len(p) != 3 or not set(p) <= {"0", "1"}:
        return p                                  # '결측' 등
    s = "+".join(c for c, v in zip("PND", p) if v == "1")
    return s or "없음"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--detail", action="store_true")
    detail = ap.parse_args().detail
    rows = list(csv.DictReader(open(SRC, encoding="utf-8-sig")))
    n = len(rows)
    print(f"오류 영상 {n}개 (정답지와 P·N·D 중 하나라도 다른 영상)\n")
    # 엑셀 표에 사람이 채운 범주·메모가 있으면 그 값을 쓴다 (csv보다 우선)
    filled = read_xlsx_fill()
    if filled:
        for r in rows:
            cat, memo = filled.get(r["id"], ("", ""))
            if cat:
                r[CAT_COL] = cat
            if memo:
                r["메모"] = memo
        print(f"(엑셀 표에서 오류 범주 {sum(1 for c, _ in filled.values() if c)}개 읽음)\n")

    print("1) 라벨별 방향: 정답지에는 있는데 LLM이 놓침(누락) / 정답지에는 없는데 LLM이 잡음(과잉)")
    print(f"{'라벨':<4}{'누락':>6}{'과잉':>6}")
    for k, c in enumerate("PND"):
        miss = sum(r["gold_PND"][k] == "1" and r["llm_PND"][k:k + 1] == "0" for r in rows)
        extra = sum(r["gold_PND"][k] == "0" and r["llm_PND"][k:k + 1] == "1" for r in rows)
        print(f"{c:<4}{miss:>6}{extra:>6}")

    print("\n2) 정답지 패턴 → LLM 패턴 (많은 순)")
    pairs = Counter((label(r["gold_PND"]), label(r["llm_PND"])) for r in rows)
    for (g, l), k in pairs.most_common():
        print(f"  정답 {g:<8} → LLM {l:<8} {k}개")

    print("\n3) 정당별·구간별 오류 수")
    print("  정당: " + ", ".join(f"{p} {k}" for p, k in sorted(Counter(r["party"] for r in rows).items())))
    print("  구간: " + ", ".join(f"{p}구간 {k}" for p, k in sorted(Counter(r["period"] for r in rows).items())))

    cats = Counter((r.get(CAT_COL) or "").strip()[:1].upper() or "(빈칸)" for r in rows)
    print("\n4) 오류 범주 (사람이 채운 H&K Table 5 범주): " + ", ".join(f"{c} {k}" for c, k in sorted(cats.items())))
    if cats.get("(빈칸)") == n:
        print("   아직 채워지지 않음. 채운 뒤 다시 실행하면 범주별 개수가 나온다")

    if detail:
        out = SRC.with_name("test80_llm_errors_summary_AI입력금지.md")
        md = ["# 테스트 80 오류 영상별 비교 (AI 입력 금지)", "",
              "| id | 구간 | 정당 | 정답 | LLM | 다른 라벨 | 범주 |", "|---|---|---|---|---|---|---|"]
        for r in rows:
            md.append(f"| {r['id']} | {r['period']} | {r['party']} | {label(r['gold_PND'])} | {label(r['llm_PND'])} | "
                      f"{r['다른 라벨']} | {(r.get(CAT_COL) or '').strip()} |")
        out.write_text("\n".join(md), encoding="utf-8")
        print(f"\n영상별 표 → {out} (사람만 볼 것)")
        write_xlsx(rows)


XLSX = SRC.with_name("test80_llm_errors_summary_AI입력금지.xlsx")


def read_xlsx_fill():
    """엑셀 표의 id → (오류 범주, 메모). 파일이 없으면 빈 dict"""
    if not XLSX.exists():
        return {}
    from openpyxl import load_workbook
    ws = load_workbook(XLSX, data_only=True)["오류 영상"]
    head = [c.value for c in ws[1]]
    i_id, i_cat, i_memo = head.index("id"), head.index("오류 범주(B/C/D/E/F)"), head.index("메모")
    out = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if row[i_id]:
            out[str(row[i_id])] = (str(row[i_cat] or "").strip(), str(row[i_memo] or "").strip())
    return out


def write_xlsx(rows):
    """영상별 비교표를 엑셀로. 오류 범주·메모 칸은 비워 두거나 기존 값을 옮겨 사람이 채운다"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    out = XLSX
    if out.exists():   # 채운 값은 위에서 rows에 옮겼다. 그래도 덮어쓰기 전에 사본을 남긴다
        import shutil
        shutil.copy2(out, out.with_name(out.stem + "_backup.xlsx"))
    wb = Workbook()
    ws = wb.active
    ws.title = "오류 영상"
    head = ["id", "구간", "정당", "정답(사람)", "LLM", "다른 라벨", "LLM 의미 단위", "오류 범주(B/C/D/E/F)", "메모"]
    ws.append(head)
    for r in rows:
        ws.append([r["id"], r["period"], r["party"], label(r["gold_PND"]), label(r["llm_PND"]), r["다른 라벨"],
                   r.get("LLM 의미 단위", ""), (r.get(CAT_COL) or "").strip(), (r.get("메모") or "").strip()])
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDDDDD")
    for col, w in zip("ABCDEFGHI", [14, 6, 12, 11, 11, 10, 80, 18, 40]):
        ws.column_dimensions[col].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
        row[7].fill = row[8].fill = PatternFill("solid", fgColor="FFF2CC")   # 사람이 채울 칸
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    wb.save(out)
    print(f"엑셀 표 → {out} (사람만 볼 것. 노란 칸에 오류 범주·메모)")


if __name__ == "__main__":
    main()
