"""테스트 80개(또는 시험 1회차) 불일치 사례를 조정 회의용 스프레드시트로 내보낸다.

입력 : output/test80/test80_video_compare.csv, test80_unit_compare.csv (scripts/compare_pilot.py --set test 결과)
출력 : output/test80/test80_adjudication_AI입력금지.xlsx
  - 영상_불일치  : 영상 단위 라벨(has_P·N·D·Q·attack·unclassified)이 갈린 영상. 정답 칸은 비워 둠
  - 의미단위     : 조정이 필요한 영상(영상 라벨 불일치, 코드가 다른 단위, 한쪽만 잡은 단위, ? 사용)의 단위 전체.
                   '조정 필요' 열 = 이 단위 자체가 불일치인지. 합의 코드·근거 칸은 비워 둠
  기준은 compare_pilot.py가 만드는 test80_disagreements.md의 영상 목록과 같다.
화면에는 개수만 출력한다(영상 ID·원문·판단 이유는 출력하지 않음).

실행 : python -I scripts/export_disagreements_xlsx.py [--set pilot|test]
"""
import argparse
import csv
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parent.parent
SETS = {
    "test": {"dir": ROOT / "output" / "test80", "prefix": "test80"},
    "pilot": {"dir": ROOT / "output" / "pilot_r1", "prefix": "pilot_r1"},
}
LABELS = ["has_P", "has_N", "has_D", "has_Q", "has_attack", "unclassified"]
OK_TYPES = {"같은 코드", "나눔 차이 (같은 코드)"}
HEAD = Font(bold=True)
FILL_TODO = PatternFill("solid", fgColor="FFF2CC")   # 사람이 채울 칸
FILL_FLAG = PatternFill("solid", fgColor="F8CBAD")   # 불일치 단위


def read(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_sheet(ws, header, rows, widths, todo_cols, flag_col=None):
    ws.append(header)
    for c in ws[1]:
        c.font = HEAD
    for r in rows:
        ws.append(r)
    wrap = Alignment(wrap_text=True, vertical="top")
    for row in ws.iter_rows(min_row=2):
        flagged = flag_col is not None and row[flag_col].value == "예"
        for i, c in enumerate(row):
            c.alignment = wrap
            if header[i] in todo_cols:
                c.fill = FILL_TODO
            elif flagged:
                c.fill = FILL_FLAG
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w
    ws.freeze_panes = "B2"
    ws.auto_filter.ref = ws.dimensions


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(SETS), default="test")
    cfg = SETS[ap.parse_args().set]
    d, pre = cfg["dir"], cfg["prefix"]
    vrows = read(d / f"{pre}_video_compare.csv")
    urows = read(d / f"{pre}_unit_compare.csv")

    units_by_id = {}
    for u in urows:
        units_by_id.setdefault(u["id"], []).append(u)

    def unit_flag(u):
        return u["type"] not in OK_TYPES or "?" in (u["code_wonseok"], u["code_awon"])

    flagged_ids = [v["id"] for v in vrows
                   if v["disagree"] or any(unit_flag(u) for u in units_by_id.get(v["id"], []))]
    order = {vid: i + 1 for i, vid in enumerate(flagged_ids)}

    wb = openpyxl.Workbook()

    # 1. 영상 단위
    ws = wb.active
    ws.title = "영상_불일치"
    vh = (["번호", "id", "링크", "구간", "정당", "불일치 라벨"]
          + [f"{k}_원석" for k in LABELS] + [f"{k}_아원" for k in LABELS]
          + ["정답 P", "정답 N", "정답 D", "근거(코드북 v1.3 규칙)", "메모"])
    vout = []
    for v in vrows:
        if v["id"] not in order:
            continue
        vout.append([order[v["id"]], v["id"], f"https://youtube.com/shorts/{v['id']}", v["period"], v["party"],
                     v["disagree"] or "(단위만 불일치)"]
                    + [int(float(v[f"{k}_wonseok"])) for k in LABELS] + [int(float(v[f"{k}_awon"])) for k in LABELS]
                    + ["", "", "", "", ""])
    write_sheet(ws, vh, vout, [6, 14, 30, 6, 12, 22] + [9] * 12 + [8, 8, 8, 40, 30],
                {"정답 P", "정답 N", "정답 D", "근거(코드북 v1.3 규칙)", "메모"})

    # 2. 의미 단위
    ws = wb.create_sheet("의미단위")
    uh = ["번호", "id", "조정 필요", "구분", "유사도",
          "원석 표현", "원석 코드", "원석 이유", "아원 표현", "아원 코드", "아원 이유",
          "합의 표현", "합의 코드(P/N/D/제외)", "근거"]
    uout = []
    for vid in flagged_ids:
        for u in units_by_id.get(vid, []):
            uout.append([order[vid], vid, "예" if unit_flag(u) else "", u["type"], u["sim"],
                         u["quote_wonseok"], u["code_wonseok"], u["memo_wonseok"],
                         u["quote_awon"], u["code_awon"], u["memo_awon"], "", "", ""])
    write_sheet(ws, uh, uout, [6, 14, 9, 16, 7, 40, 8, 30, 40, 8, 30, 30, 12, 30],
                {"합의 표현", "합의 코드(P/N/D/제외)", "근거"}, flag_col=2)

    out = d / f"{pre}_adjudication_AI입력금지.xlsx"
    wb.save(out)
    n_vid_label = sum(1 for v in vrows if v["id"] in order and v["disagree"])
    print(f"저장: {out}")
    print(f"조정 대상 영상 {len(flagged_ids)}개 (영상 라벨 불일치 {n_vid_label}, 단위만 불일치 {len(flagged_ids) - n_vid_label})")
    print(f"의미 단위 {len(uout)}행 (조정 필요 {sum(1 for r in uout if r[2] == '예')})")


if __name__ == "__main__":
    main()
