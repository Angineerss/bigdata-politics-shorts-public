"""조정 시트의 영상 정답 P/N/D 빈칸을 의미단위 시트의 합의 코드로 채운다.

영상 라벨은 그 영상의 의미 단위에서 나온다: 단위 코드에 P가 하나라도 있으면 정답 P=1 (N·D도 같음),
P·N·D 단위가 하나도 없으면(모두 '제외') 세 칸 모두 0 = 미분류.
단위 코드 = '조정 필요'가 '예'인 행은 '합의 코드(P/N/D/제외)', 아닌 행은 코더 코드(두 코더가 같음).
evaluate_llm_test80.py의 '단위 시트와 다름' 점검과 같은 규칙이다.

- **빈 칸만** 채운다. 이미 채운 값은 바꾸지 않고, 단위에서 나온 값과 다르면 번호만 알린다.
- 합의 코드가 빈 '조정 필요' 단위가 있는 영상은 채우지 않고 번호만 알린다.
- 근거 칸이 빈 영상(이미 채워져 있던 영상 포함, 단위 코드와 어긋나는 영상 제외)에는 '(자동) 의미단위 합의 코드에서 산출'을 넣는다.
- 원본은 덮어쓰지 않고 `_filled` 사본으로 저장한다. 두 코더가 확인한 뒤 원본과 바꾼다.
- 화면에는 개수와 '번호'(영상_불일치 시트 번호 열)만 출력한다. 영상 ID·원문·판단 이유는 출력하지 않는다.

실행(원석이 직접 터미널에서): python -I scripts/fill_video_gold_from_units.py
확인 뒤: python -I scripts/check_adjudication_test80.py --gold output/test80/test80_adjudication_AI입력금지_filled.xlsx
"""
import argparse
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "output" / "test80"
AUTO_REASON = "(자동) 의미단위 합의 코드에서 산출"


def s(v):
    return "" if v is None else str(v).strip()


def code1(v):
    t = s(v)
    if not t:
        return ""
    if t.startswith("제외"):
        return "제외"
    c = t[:1].upper()
    return c if c in "PND" else "기타"


def b01(v):
    t = s(v)
    return int(float(t)) if t in ("0", "1", "0.0", "1.0") else None


def cols(ws):
    return {s(c.value): i for i, c in enumerate(ws[1], start=1) if s(c.value)}


def nums(xs):
    return ", ".join(str(x) for x in xs) if xs else "없음"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, default=D / "test80_adjudication_AI입력금지.xlsx")
    ap.add_argument("--out", type=Path, default=None)
    a = ap.parse_args()
    out = a.out or a.gold.with_name(a.gold.stem + "_filled.xlsx")
    if out.resolve() == a.gold.resolve():
        raise SystemExit("출력 파일이 원본과 같음. 원본은 덮어쓰지 않는다")

    wb = openpyxl.load_workbook(a.gold)
    wv, wu = wb["영상_불일치"], wb["의미단위"]
    cv, cu = cols(wv), cols(wu)
    need_v = ["번호", "id", "정답 P", "정답 N", "정답 D", "근거(코드북 v1.3 규칙)"]
    need_u = ["id", "조정 필요", "원석 코드", "아원 코드", "합의 코드(P/N/D/제외)"]
    miss = [c for c in need_v if c not in cv] + [c for c in need_u if c not in cu]
    if miss:
        raise SystemExit(f"열이 없음: {miss}")

    # 영상별 단위 코드
    codes, blank, odd = {}, set(), set()
    for r in range(2, wu.max_row + 1):
        vid = s(wu.cell(r, cu["id"]).value)
        if not vid:
            continue
        if s(wu.cell(r, cu["조정 필요"]).value) == "예":
            c = code1(wu.cell(r, cu["합의 코드(P/N/D/제외)"]).value)
            if not c:
                blank.add(vid)
                continue
        else:
            c = code1(wu.cell(r, cu["원석 코드"]).value) or code1(wu.cell(r, cu["아원 코드"]).value)
        if c == "기타":
            odd.add(vid)
            continue
        codes.setdefault(vid, set()).add(c)

    filled, kept, conflict, skip_blank, skip_odd, no_units = [], [], [], [], [], []
    reason_filled = []
    for r in range(2, wv.max_row + 1):
        vid = s(wv.cell(r, cv["id"]).value)
        if not vid:
            continue
        n = wv.cell(r, cv["번호"]).value
        if vid in blank:
            skip_blank.append(n)
            continue
        if vid in odd:
            skip_odd.append(n)
            continue
        if vid not in codes:
            no_units.append(n)
            continue
        derived = {c: int(c in codes[vid]) for c in "PND"}
        wrote = False
        for c in "PND":
            cell = wv.cell(r, cv[f"정답 {c}"])
            cur = b01(cell.value)
            if s(cell.value) == "":
                cell.value = derived[c]
                wrote = True
            elif cur is None or cur != derived[c]:
                conflict.append(n)
        if wrote:
            filled.append(n)
        else:
            kept.append(n)
        rc = wv.cell(r, cv["근거(코드북 v1.3 규칙)"])
        if not s(rc.value) and n not in conflict:  # 단위 코드와 어긋나는 영상은 빼고
            rc.value = AUTO_REASON
            reason_filled.append(n)

    wb.save(out)
    conflict = sorted(set(conflict), key=str)
    print(f"저장: {out}")
    print(f"채운 영상 {len(filled)}개 / 이미 채워져 있어 그대로 둔 영상 {len(kept)}개")
    print(f"근거 칸에 자동 문구를 넣은 영상: {nums(reason_filled)}")
    print(f"[확인] 이미 있던 값이 단위 합의 코드와 다른 영상 (바꾸지 않음): {nums(conflict)}")
    print(f"[미완] 합의 코드가 빈 조정 필요 단위가 있어 채우지 않은 영상: {nums(skip_blank)}")
    print(f"[미완] 단위 코드에 P/N/D/제외가 아닌 값이 있어 채우지 않은 영상: {nums(skip_odd)}")
    print(f"[확인] 의미단위 시트에 단위가 없어 채우지 않은 영상: {nums(no_units)}")
    print("다음: 위 번호를 시트에서 고친 뒤 check_adjudication_test80.py --gold <이 파일>로 다시 점검")


if __name__ == "__main__":
    main()
