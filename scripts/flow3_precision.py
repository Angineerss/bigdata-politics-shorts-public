"""흐름 3(비상계엄) 확장 키워드 정밀도 판정: 판정 시트 만들기와 집계.

실행:
  python -I scripts/flow3_precision.py sheet   # 판정 시트 만들기 (이미 있으면 덮어쓰지 않음)
  python -I scripts/flow3_precision.py score   # 사람이 채운 시트를 집계

입력:
  output/flow3/precision/flow3_precision_sample.csv  scripts/flow3_select.py가 seed 2026으로 뽑은 20개
                                     (정당 채널 중 확장 키워드로만 걸린 107개에서 추출)
  data/analysis_corpus.csv, data/flow3_docs.csv
출력:
  output/flow3/precision/flow3_precision_sheet.xlsx  판정 시트 (relevant·judge·memo 칸은 사람이 채움)
  output/flow3/precision/flow3_precision_result.md   집계 결과 (score 실행 시)

판정 기준 (결과를 보기 전에 정함):
  relevant = 1  2024-12-03 비상계엄 또는 그 직접 후속 사건(윤석열 탄핵소추·탄핵심판·파면,
                윤석열 체포·구속·구속 취소, 내란 수사·재판)을 다룸
  relevant = 0  계엄과 연결되지 않은 다른 탄핵(법관·한덕수·최상목 등), 계엄 언급 없는 부정선거 주장,
                다른 인물의 체포·구속 등
  애매하면 0/1 중 하나를 고르고 memo에 이유를 적음. 판정은 사람만 한다 (Claude가 채우지 않음)
"""
import csv
import math
import os
import sys
import unicodedata

SAMPLE = "output/flow3/precision/flow3_precision_sample.csv"
OUTDIR = "output/flow3/precision"
SHEET = f"{OUTDIR}/flow3_precision_sheet.xlsx"
RESULT = f"{OUTDIR}/flow3_precision_result.md"


def read_csv(p):
    return list(csv.DictReader(open(p, encoding="utf-8-sig")))


def make_sheet():
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    if os.path.exists(SHEET):
        sys.exit(f"{SHEET}가 이미 있습니다. 판정 내용을 지우지 않도록 덮어쓰지 않습니다.")
    os.makedirs(OUTDIR, exist_ok=True)
    sample = read_csv(SAMPLE)
    ids = {r["id"] for r in sample}
    corpus = {r["id"]: r for r in read_csv("data/analysis_corpus.csv") if r["id"] in ids}

    wb = Workbook()
    ws = wb.active
    ws.title = "판정"
    head = ["no", "id", "url", "date", "party", "matched", "title", "text", "ocr_text",
            "relevant (1/0)", "judge", "memo"]
    ws.append(head)
    for i, r in enumerate(sample, 1):
        c = corpus.get(r["id"], {})
        nfc = lambda s: unicodedata.normalize("NFC", s or "")
        ws.append([i, r["id"], f"https://www.youtube.com/shorts/{r['id']}", r["date"], r["party"],
                   r["matched"], nfc(r["title"]), nfc(c.get("text")), nfc(c.get("ocr_text")), "", "", ""])
    widths = [4, 13, 22, 11, 12, 14, 40, 80, 30, 10, 8, 30]
    for col, w in zip("ABCDEFGHIJKL", widths):
        ws.column_dimensions[col].width = w
    for cell in ws[1]:
        cell.font = Font(bold=True)
    fill = PatternFill("solid", fgColor="FFF2CC")
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(wrap_text=True, vertical="top")
        for cell in row[9:]:
            cell.fill = fill
    ws.freeze_panes = "C2"

    g = wb.create_sheet("기준")
    for line in __doc__.split("판정 기준")[1].strip().splitlines():
        g.append([line.strip()])
    g.column_dimensions["A"].width = 110
    wb.save(SHEET)
    print(f"판정 시트 {SHEET} ({len(sample)}개). 노란 칸(relevant·judge·memo)을 채운 뒤 score를 실행하세요.")


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def score():
    from openpyxl import load_workbook

    ws = load_workbook(SHEET, read_only=True)["판정"]
    rows = list(ws.iter_rows(values_only=True))
    head, body = rows[0], rows[1:]
    ix = {h: i for i, h in enumerate(head)}
    vals = [str(r[ix["relevant (1/0)"]]).strip() for r in body]
    bad = [i + 1 for i, v in enumerate(vals) if v not in ("0", "1")]
    if bad:
        sys.exit(f"relevant가 0/1이 아닌 행(no): {bad}")
    k, n = sum(v == "1" for v in vals), len(vals)
    lo, hi = wilson(k, n)

    docs = read_csv("data/flow3_docs.csv")
    n_ext = sum(d["match_kind"] == "ext" and d["actor"] == "정당채널" for d in docs)
    n_ext_all = sum(d["match_kind"] == "ext" for d in docs)
    by_party = {}
    for r, v in zip(body, vals):
        p = r[ix["party"]]
        a, b = by_party.get(p, (0, 0))
        by_party[p] = (a + (v == "1"), b + 1)

    lines = [
        "# 흐름 3 확장 키워드 정밀도 판정 결과", "",
        f"- 표본: 정당 채널 중 확장 키워드로만 걸린 {n_ext}개에서 무작위 {n}개 (seed 2026, `scripts/flow3_select.py`)",
        f"- 판정자: {', '.join(sorted({str(r[ix['judge']]) for r in body if r[ix['judge']]})) or '(미기재)'}",
        f"- **정밀도 {k}/{n} = {k/n:.2f}** (95% Wilson CI [{lo:.2f}, {hi:.2f}])",
        f"- 추정 무관 영상: 정당 채널 확장 {n_ext}개 × {1-k/n:.2f} ≈ {n_ext*(1-k/n):.0f}개 "
        f"(전체 655개 중 {n_ext*(1-k/n)/655:.1%}). 후보 채널 확장 {n_ext_all-n_ext}개는 표본 밖",
        "", "| 정당 | 관련/표본 |", "|---|---|",
    ] + [f"| {p} | {a}/{b} |" for p, (a, b) in sorted(by_party.items())]
    memos = [(r[ix["no"]], r[ix["memo"]]) for r in body if r[ix["memo"]]]
    if memos:
        lines += ["", "## 메모", ""] + [f"- {no}: {m}" for no, m in memos]
    open(RESULT, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    {"sheet": make_sheet, "score": score}.get(sys.argv[1] if len(sys.argv) > 1 else "", lambda: sys.exit(__doc__))()
