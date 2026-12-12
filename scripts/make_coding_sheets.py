"""코더별 메시지 코딩 시트(xlsx → 구글 스프레드시트) 만들기. 영상별 블록 양식 (2026-12-05).

입력 : data/coding_sample_276.csv (R/12_coding_sample.R), data/analysis_corpus.csv
출력 : data/coding/coding_<set>_<coder>.xlsx  (드라이브에 올리면 구글 스프레드시트로 변환)
실행 : python -I scripts/make_coding_sheets.py --set test
       (--set test = 테스트 80개, eval 열 기준. 코드북 v1.0 동결 뒤 코딩. pilot/main = set 열 기준 예전 묶음)

양식은 GPT-6.2-sol로 만든 '숏츠_영상별_세칸_코딩양식'을 따른다. 고친 점:
  - 실제 표본(시험 59 / 본 216)으로 영상 블록을 만든다. 코더마다 순서를 다르게 섞는다(seed 고정)
  - 자동 출처 후보(sources_exact)가 화면 글자(OCR)도 검사한다 (원 양식은 제목·자막만 검사해 OCR 인용이 '확인 필요'로 나옴)
  - 인용 앞뒤 공백은 무시하고 찾는다 (TRIM)
  - 메타데이터에 구간을 넣고, 소요 시간(분) 칸을 둔다 (방법론 4.4절: 의미 단위 코딩 시간 측정)
  - OCR 칸 문구를 '(추출 안 함)'으로 바꾼다. OCR을 돌리지 않은 영상이지 화면 글자가 없다는 뜻이 아님
  - 영상집계에 '점검' 열: 해당 표현만 있고 분류가 없거나, 분류만 있고 표현이 없는 행 수
  - 원문 칸 행 높이를 글자 수에 맞춘다 (구글 시트는 병합 셀 높이를 자동으로 맞추지 않음)
  - 유튜브 링크를 넣지 않는다 (사람과 LLM이 같은 텍스트만 본다, 방법론 3.2절)
"""
import argparse
import csv
import math
import random
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

CODERS = {"wonseok": ("원석", 20261205), "awon": ("아원", 20261206)}
PERIOD_LABEL = {"1": "1구간 20대 대선", "2": "2구간 8회 지선", "3": "3구간 22대 총선",
                "4": "4구간 21대 대선", "5": "5구간 9회 지선"}
EMPTY = {"", "NA"}
N_UNITS = 20                    # 영상당 분류 기록 행 수
STATUS = "미완료,완료,텍스트 오류"
# 분류 값은 글자로 시작한다: 구글 시트는 + 나 - 로 시작하는 입력을 수식으로 읽어 오류를 낸다 (2026-12-05)
LABEL = {"+": "P (+)", "-": "N (-)", "/": "D (/)", "?": "?"}
CODES = ",".join(LABEL.values())

NAVY, TEAL, PALE, ROWF, NOTE = "213E55", "236C74", "E9EFF3", "F1F7FC", "FFF2D5"
TXT, BLUE = "24394A", "1553A5"
CODE_FILL = {LABEL["+"]: "D9EAD3", LABEL["-"]: "FCE5CD", LABEL["/"]: "F4CCCC", LABEL["?"]: "FFF2CC"}


def fill(c):
    return PatternFill("solid", fgColor=c)


THIN = Side(style="thin", color="C9D3DC")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def clean(x):
    return "" if x is None or x.strip() in EMPTY else x.strip()


def text_height(s, chars_per_line=72, line_pt=15, min_pt=22):
    lines = sum(max(1, math.ceil(len(part) / chars_per_line)) for part in s.split("\n"))
    return min(409, max(min_pt, lines * line_pt + 8))


def put(ws, ref, value, *, bold=False, color=TXT, bg=None, size=11, wrap=True, merge=None, border=False):
    c = ws[ref]
    c.value = value
    c.font = Font(bold=bold, color=color, size=size)
    c.alignment = Alignment(wrap_text=wrap, vertical="top")
    if bg:
        c.fill = fill(bg)
    if border:
        c.border = BOX
    if merge:
        ws.merge_cells(merge)
    return c


def build(rows, coder_ko, out_path, set_label="영상별 기록"):
    wb = Workbook()
    ws = wb.active
    ws.title = "코딩"
    ws.column_dimensions["A"].width = 80
    ws.column_dimensions["B"].width = 18
    ws.column_dimensions["C"].width = 56

    put(ws, "A1", f"숏츠 독립 코딩 | {set_label} | 코더 {coder_ko} | 영상 {len(rows)}개",
        bold=True, color="FFFFFF", bg=NAVY, size=15, merge="A1:C1")
    ws.row_dimensions[1].height = 34
    put(ws, "A2", "P (+) Positive  |  N (-) Negative  |  D (/) Dirty  |  ? N과 D 사이 판단 보류. 분류는 드롭다운에서 고른다.   "
                  "코드북_v1.3(동결판)을 옆에 두고 코딩한다. 다른 코더와 상의하지 않고, 다른 코더 시트와 LLM 결과를 보지 않는다.",
        bold=True, color="77551A", bg=NOTE, merge="A2:C2")
    ws.row_dimensions[2].height = 34

    dv_status = DataValidation(type="list", formula1=f'"{STATUS}"', allow_blank=False)
    dv_code = DataValidation(type="list", formula1=f'"{CODES}"', allow_blank=True,
                             error="P (+), N (-), D (/), ? 중 하나", showErrorMessage=True)
    dv_min = DataValidation(type="decimal", operator="between", formula1="0", formula2="120", allow_blank=True,
                            error="0~120 사이의 분", showErrorMessage=True)
    for dv in (dv_status, dv_code, dv_min):
        ws.add_data_validation(dv)

    blocks = []
    r = 4
    for k, v in enumerate(rows, start=1):
        title = v["title"] or "(제목 없음)"
        speech = v["text"] or "(음성 자막 없음)"
        ocr = v["ocr_text"] or "(추출 안 함)"
        b = {"id": v["id"], "party": v["party"], "date": v["date"], "actor": v["actor_name"],
             "period": v["period"], "ocr_ok": int(v["ocr_text"] != "")}

        put(ws, f"A{r}", f"영상 {k:02d}  |  {title}", bold=True, color="FFFFFF", bg=TEAL, size=12, merge=f"A{r}:C{r}")
        ws.row_dimensions[r].height = 35
        meta = [("영상 ID", v["id"], "검토 상태 ↓"),
                ("정당 / 채널", v["party"], v["actor_name"]),
                ("게시일 / 구간", f'{v["date"]}  ({PERIOD_LABEL[v["period"]]})', "미완료"),
                ("소요 시간(분)", None, "← 영상 하나를 끝낼 때마다 숫자로")]
        for i, (a, bval, cval) in enumerate(meta):
            rr = r + 1 + i
            put(ws, f"A{rr}", a, bg=PALE)
            put(ws, f"B{rr}", bval, border=True)
            put(ws, f"C{rr}", cval, color="5B6B78" if i in (0, 3) else TXT, bg="DFEDFC" if i == 2 else None)
            ws.row_dimensions[rr].height = 24
        b["status"] = f"C{r + 3}"
        b["minutes"] = f"B{r + 4}"
        dv_status.add(b["status"])
        dv_min.add(b["minutes"])
        ws[b["status"]].font = Font(bold=True, color=BLUE)

        sec = r + 5
        for label, body, key in (("1) 제목", title, "title"), ("2) 음성 자막", speech, "speech"),
                                 ("3) 화면 글자 (OCR)", ocr, "ocr")):
            put(ws, f"A{sec}", label, bold=True, bg=PALE, merge=f"A{sec}:C{sec}")
            ws.row_dimensions[sec].height = 22
            put(ws, f"A{sec + 1}", body, merge=f"A{sec + 1}:C{sec + 1}")
            ws.row_dimensions[sec + 1].height = text_height(body)
            b[key] = f"A{sec + 1}"
            sec += 2

        put(ws, f"A{sec}", "4) 메시지 분류 기록 — 아래 세 칸만 작성 (줄이 모자라면 판단 이유에 '줄 부족' 메모)",
            bold=True, color="FFFFFF", bg=TEAL, merge=f"A{sec}:C{sec}")
        ws.row_dimensions[sec].height = 25
        for col, h in zip("ABC", ("해당 표현 (원문 그대로 복사)", "잠정 분류", "판단 이유")):
            put(ws, f"{col}{sec + 1}", h, bold=True, bg=PALE, border=True)
        ws.row_dimensions[sec + 1].height = 25
        u0, u1 = sec + 2, sec + 1 + N_UNITS
        for rr in range(u0, u1 + 1):
            for col in "ABC":
                c = ws[f"{col}{rr}"]
                c.fill = fill(ROWF)
                c.border = BOX
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if col == "B" else None)
                c.font = Font(color=BLUE)
                c.number_format = "@"          # 일반 텍스트: - 나 = 로 시작하는 인용·메모도 수식으로 안 읽힘
            ws.row_dimensions[rr].height = 36
        dv_code.add(f"B{u0}:B{u1}")
        for code, colr in CODE_FILL.items():
            ws.conditional_formatting.add(f"B{u0}:B{u1}",
                                          FormulaRule(formula=[f'$B{u0}="{code}"'], fill=fill(colr)))
        b["u0"], b["u1"] = u0, u1
        put(ws, f"A{u1 + 1}", "영상 검토가 끝나면 위의 검토 상태를 '완료'로 바꾼다 (메시지가 0개인 영상도 완료). "
                              "텍스트가 비었거나 읽을 수 없으면 '텍스트 오류'.",
            color="5B6B78", bg=PALE, merge=f"A{u1 + 1}:C{u1 + 1}")
        ws.row_dimensions[u1 + 1].height = 24
        blocks.append(b)
        r = u1 + 3
    ws.freeze_panes = "A3"

    # 영상집계
    s = wb.create_sheet("영상집계")
    head = ["id", "party", "date", "actor_name", "period", "status", "minutes", "n_pos", "n_neg", "n_dirty",
            "n_unsure", "unclassified", "점검_빈칸", "ocr_available"]
    s.append(head)
    for i, b in enumerate(blocks, start=2):
        A, B = f"'코딩'!$A${b['u0']}:$A${b['u1']}", f"'코딩'!$B${b['u0']}:$B${b['u1']}"
        s.append([b["id"], b["party"], b["date"], b["actor"], b["period"],
                  f"='코딩'!{b['status']}", f"=IF('코딩'!{b['minutes']}=\"\",\"\",'코딩'!{b['minutes']})",
                  f'=COUNTIFS({A},"<>",{B},"{LABEL["+"]}")', f'=COUNTIFS({A},"<>",{B},"{LABEL["-"]}")',
                  f'=COUNTIFS({A},"<>",{B},"{LABEL["/"]}")', f'=COUNTIFS({A},"<>",{B},"~?")',
                  f'=IF(F{i}<>"완료","",IF(K{i}>0,"보류",IF(SUM(H{i}:J{i})=0,1,0)))',
                  f'=COUNTIFS({A},"<>",{B},"")+COUNTIFS({A},"",{B},"<>")',
                  b["ocr_ok"]])
    for col, w in zip("ABCDEFGHIJKLMN", (14, 12, 11, 18, 7, 10, 8, 7, 7, 8, 9, 11, 10, 12)):
        s.column_dimensions[col].width = w
    s.freeze_panes = "B2"
    s.conditional_formatting.add(f"M2:M{len(blocks) + 1}", FormulaRule(formula=["$M2>0"], fill=fill("F4CCCC")))

    # 의미단위_내보내기
    e = wb.create_sheet("의미단위_내보내기")
    e.append(["id", "unit_index", "quote", "code", "memo", "sources_exact"])
    for b in blocks:
        for j, rr in enumerate(range(b["u0"], b["u1"] + 1), start=1):
            q = f"'코딩'!A{rr}"
            t = f"TRIM({q})"
            src = (f'IF(ISNUMBER(FIND({t},\'코딩\'!{b["title"]})),"title;","")'
                   f'&IF(ISNUMBER(FIND({t},\'코딩\'!{b["speech"]})),"speech;","")'
                   f'&IF(ISNUMBER(FIND({t},\'코딩\'!{b["ocr"]})),"ocr;","")')
            e.append([f'=IF({q}="","","{b["id"]}")', f'=IF({q}="","",{j})', f'=IF({q}="","",{q})',
                      f"=IF(OR({q}=\"\",'코딩'!B{rr}=\"\"),\"\",'코딩'!B{rr})",
                      f"=IF(OR({q}=\"\",'코딩'!C{rr}=\"\"),\"\",'코딩'!C{rr})",
                      f'=IF({q}="","",IF(({src})="","확인 필요",{src}))'])
    for col, w in zip("ABCDEF", (14, 9, 70, 6, 40, 20)):
        e.column_dimensions[col].width = w
    e.freeze_panes = "A2"

    # 사용안내
    g = wb.create_sheet("사용안내")
    g.append(["항목", "설명"])
    for row in [
        ("순서", "영상 블록마다 1) 제목 2) 음성 자막 3) 화면 글자를 모두 읽는다. 유튜브 영상은 보지 않는다(LLM과 같은 텍스트만 본다)."),
        ("판정", "코드북 4장: Q1 게시 주체 자신의 정치적 주장인가 → Q2 누구를 향하나(N과 D는 국내 정치 대상만) → Q3 어떻게 말하나."),
        ("입력", "해당 표현을 원문에서 그대로 복사(고치거나 줄이지 않음, 받아쓰기 오류도 그대로) → 잠정 분류를 드롭다운에서 선택 → 판단 이유. "
                 "한 줄 = 의미 단위 하나. '내용 다'처럼 묶어 쓰지 않는다."),
        ("출처 중복", "같은 주장이 제목·자막·화면 글자에 함께 나오면 한 줄로만 적는다. 출처는 적지 않는다: "
                      "의미단위_내보내기의 sources_exact가 원문 문자열로 자동으로 찾는다('확인 필요'는 복사한 표현이 원문과 달라진 경우)."),
        ("0개 영상", "P N D ? 가 하나도 없으면 표를 비워 두고 상태만 '완료'. 영상집계에서 unclassified = 1."),
        ("상태", "미완료 → 완료. 텍스트가 비었거나 읽을 수 없으면 '텍스트 오류'(결측으로 처리, Unclassified 아님)."),
        ("소요 시간", "영상 하나를 끝낼 때마다 분 단위 숫자. 의미 단위 코딩에 드는 시간을 보고하는 데 쓴다."),
        ("점검", "영상집계의 점검_빈칸이 0보다 크면(빨간색) 해당 표현만 있고 분류가 없거나, 분류만 있고 표현이 없는 줄이 있다."),
        ("분류 값", "P (+), N (-), D (/), ? 는 코드북의 + - / ? 와 같다. 구글 시트는 + 나 - 로 시작하는 입력을 수식으로 읽어 "
                     "오류를 내므로 글자로 시작하게 했다. 다른 칸에서 같은 오류가 나면 맨 앞에 ' (작은따옴표)를 붙인다."),
        ("자동 시트", "영상집계와 의미단위_내보내기는 수식이다. 고치지 않는다. 코딩 시트의 머리말·행 구성도 바꾸지 않는다(행을 끼워 넣으면 수식이 어긋남)."),
    ]:
        g.append(list(row))
    g.column_dimensions["A"].width = 12
    g.column_dimensions["B"].width = 120
    for row in g.iter_rows(min_row=1):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    for c in g[1]:
        c.font = Font(bold=True)
        c.fill = fill(PALE)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["pilot", "main", "test"], required=True)
    args = ap.parse_args()

    sample = [r for r in csv.DictReader(open("data/coding_sample_276.csv", encoding="utf-8-sig"))
              if (r["eval"] == "test" if args.set == "test" else r["set"] == args.set)]
    meta = {r["id"]: r for r in sample}
    corpus = {}
    for r in csv.DictReader(open("data/analysis_corpus.csv", encoding="utf-8-sig")):
        if r["id"] in meta:
            corpus[r["id"]] = {"title": clean(r["title"]), "text": clean(r["text"]),
                               "ocr_text": clean(r["ocr_text"])}
    assert len(corpus) == len(sample), "표본 id가 코퍼스에 없음"

    base = sorted(sample, key=lambda r: r["id"])
    for coder, (coder_ko, seed) in CODERS.items():
        rows = base[:]
        random.Random(seed).shuffle(rows)            # make_coding_docs.py와 같은 순서
        rows = [{**m, **corpus[m["id"]]} for m in rows]
        out = Path(f"data/coding/coding_{args.set}_{coder}.xlsx")
        build(rows, coder_ko, out, {"test": "본 평가(테스트)", "pilot": "시험", "main": "본 평가"}[args.set])
        print(out, len(rows))


if __name__ == "__main__":
    main()
