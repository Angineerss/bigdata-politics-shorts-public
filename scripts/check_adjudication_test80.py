"""테스트 80개 조정 시트(정답지) 점검: 규칙대로, 일관되게, 치우침 없이 채웠는지.

정답이 '맞는지'는 판정하지 않는다(참값이 없음). 형식·규칙·일관성·치우침을 기계적으로 점검해
사람이 다시 볼 곳을 번호로 알려 준다. **영상 ID·원문·판단 이유는 출력하지 않고 개수·비율·번호만** 출력한다
(정답지는 같은 계열 LLM을 평가하는 데 쓰이므로 AI가 내용을 보지 않게 하려는 것, 방법론 5장).
'번호' = 조정 시트 '번호' 열(영상), '행' = 의미단위 시트의 엑셀 행 번호.

입력: output/test80/test80_adjudication_AI입력금지.xlsx (영상_불일치, 의미단위 시트)
      output/test80/test80_video_compare.csv, test80_unit_compare.csv(처음 내보낸 단위, 행 수 비교용),
      data/coding_sample_276.csv
출력: 화면 + output/test80/test80_adjudication_check.md (같은 내용)

점검 항목
  [오류] 고쳐야 하는 것   : 정답 P/N/D가 0/1이 아님, 근거 빈칸, 합의 코드 빈칸·잘못된 값·?, 조정 대상 누락,
                           테스트 80개가 아닌 영상·중복, 코더 원래 판정 칸이 바뀜, 단위 시트와 영상 정답 불일치,
                           두 코더가 일치했던 단위의 코드가 시트에서 사라짐
  [확인] 사람이 볼 것     : 처음보다 단위 행이 줄거나 는 영상, 두 코더가 같았던 라벨을 바꿈, 근거에 v1.4 후보 기준 낱말, 같은(비슷한) 표현에 다른 합의 코드
  [보고] 수치             : 최종 판정이 원석·아원·제3안과 같은 비율(방법론 4.4절), 게시 정당별 D 비율, 코딩 순서 앞·뒤 반 D 비율

실행(원석이 직접 터미널에서): python -I scripts/check_adjudication_test80.py
"""
import argparse
import csv
import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "output" / "test80"
LAB3 = "PND"
V14_WORDS = ["사실", "허위", "거짓", "가짜", "프레임", "프레이밍", "framing", "과도", "비정치", "사생활"]
SIM_MIN = 0.85


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sheet_rows(ws):
    """(엑셀 행 번호, dict) 목록. 빈 행은 건너뜀."""
    rows = list(ws.iter_rows(values_only=True))
    head = [str(h).strip() if h is not None else "" for h in rows[0]]
    out = []
    for i, r in enumerate(rows[1:], start=2):
        if any(c not in (None, "") for c in r):
            out.append((i, dict(zip(head, r))))
    return head, out


def s(v):
    return "" if v is None else str(v).strip()


def b01(v):
    t = s(v)
    return int(float(t)) if t in ("0", "1", "0.0", "1.0") else None


def code1(v):
    t = s(v)
    if not t:
        return ""
    if t.startswith("제외"):
        return "제외"
    c = t[:1].upper()
    return c if c in "PND?" else "?잘못"


def norm(t):
    return re.sub(r"[\s\.,!?·…\"'“”‘’()\[\]#]+", "", s(t))


def nums(xs, cap=40):
    xs = sorted(set(xs), key=lambda x: (isinstance(x, str), x))
    if not xs:
        return "없음"
    more = f" 외 {len(xs) - cap}개" if len(xs) > cap else ""
    return ", ".join(str(x) for x in xs[:cap]) + more


def pct(a, n):
    return f"{a}/{n} ({a / n:.0%})" if n else "0/0"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gold", type=Path, default=D / "test80_adjudication_AI입력금지.xlsx")
    ap.add_argument("--video-compare", type=Path, default=D / "test80_video_compare.csv")
    ap.add_argument("--unit-compare", type=Path, default=D / "test80_unit_compare.csv")
    ap.add_argument("--sample", type=Path, default=ROOT / "data" / "coding_sample_276.csv")
    ap.add_argument("--out", type=Path, default=D / "test80_adjudication_check.md")
    a = ap.parse_args()

    vcomp = read_csv(a.video_compare)
    vc = {v["id"]: v for v in vcomp}
    order = {v["id"]: i for i, v in enumerate(vcomp)}  # 코딩 시트 순서 = video_compare 순서로 가정
    test_ids = {r["id"] for r in read_csv(a.sample) if r.get("eval") == "test"}
    wb = openpyxl.load_workbook(a.gold, data_only=True)

    err, chk, rep = [], [], []

    # ---------- 시트·열 ----------
    need_v = ["번호", "id", "정답 P", "정답 N", "정답 D", "근거(코드북 v1.3 규칙)"]
    need_u = ["번호", "id", "조정 필요", "원석 표현", "원석 코드", "아원 표현", "아원 코드",
              "합의 표현", "합의 코드(P/N/D/제외)", "근거"]
    for name in ("영상_불일치", "의미단위"):
        if name not in wb.sheetnames:
            raise SystemExit(f"[오류] 시트 '{name}'이 없음. 시트 이름을 바꿨는지 확인")
    vhead, vrows = sheet_rows(wb["영상_불일치"])
    uhead, urows = sheet_rows(wb["의미단위"])
    miss = [c for c in need_v if c not in vhead] + [c for c in need_u if c not in uhead]
    if miss:
        raise SystemExit(f"[오류] 열이 없음: {miss}. 열 이름을 바꿨는지 확인")

    # ---------- 1. 영상_불일치 시트 ----------
    bad01, no_reason, dup, not_test, coder_changed = [], [], [], [], []
    seen = Counter(s(r["id"]) for _, r in vrows)
    final = {}
    no = {}
    for _, r in vrows:
        vid, n = s(r["id"]), r["번호"]
        no[vid] = n
        if seen[vid] > 1:
            dup.append(n)
        if vid not in test_ids or vid not in vc:
            not_test.append(n)
            continue
        vals = [b01(r[f"정답 {c}"]) for c in LAB3]
        if None in vals:
            bad01.append(n)
        else:
            final[vid] = dict(zip(LAB3, vals))
        if not s(r["근거(코드북 v1.3 규칙)"]):
            no_reason.append(n)
        for c in LAB3:
            for who, col in (("wonseok", "원석"), ("awon", "아원")):
                key = f"has_{c}_{col}"
                if key in r and b01(r[key]) is not None and b01(r[key]) != int(float(vc[vid][f"has_{c}_{who}"])):
                    coder_changed.append(n)

    def needs_adj(v):
        lab_diff = any(v[f"has_{c}_wonseok"] != v[f"has_{c}_awon"] for c in LAB3)
        q = int(float(v["has_Q_wonseok"])) or int(float(v["has_Q_awon"]))
        return lab_diff or q

    missing = [vid for vid, v in vc.items() if needs_adj(v) and vid not in no]
    err += [
        ("정답 P/N/D가 0/1이 아닌 영상(빈칸 포함)", bad01),
        ("근거 칸이 빈 영상", no_reason),
        ("같은 영상이 두 번 나옴", dup),
        ("테스트 80개가 아닌 영상", not_test),
        ("코더 원래 판정 칸(has_*_원석/아원)이 비교 파일과 다름", coder_changed),
    ]
    if missing:
        err.append((f"두 코더 라벨이 다르거나 ?가 있는데 조정 시트에 없는 영상 {len(missing)}개 (번호 없음, 시트에 다시 넣어야 함)", ["누락"]))

    # ---------- 2. 의미단위 시트 ----------
    u_blank, u_bad, u_q, u_noreason = [], [], [], []
    unit_codes = defaultdict(set)
    units = []  # (행, 번호, 비교용 표현, 최종 코드)
    for row, r in urows:
        vid = s(r["id"])
        if s(r["조정 필요"]) == "예":
            c = code1(r["합의 코드(P/N/D/제외)"])
            if not c:
                u_blank.append(row)
                continue
            if c == "?":
                u_q.append(row)
                continue
            if c == "?잘못":
                u_bad.append(row)
                continue
            if not s(r["근거"]):
                u_noreason.append(row)
            text = s(r["합의 표현"]) or s(r["원석 표현"]) or s(r["아원 표현"])
        else:
            c = code1(r["원석 코드"]) or code1(r["아원 코드"])
            text = s(r["원석 표현"]) or s(r["아원 표현"])
        if c in ("P", "N", "D"):
            unit_codes[vid].add(c)
        if c in ("P", "N", "D") and norm(text):
            units.append((row, r["번호"], norm(text), c))
    err += [
        ("조정 필요 단위의 합의 코드 빈칸 (행)", u_blank),
        ("합의 코드에 ?가 남음 (행)", u_q),
        ("합의 코드가 P/N/D/제외가 아님 (행)", u_bad),
    ]
    chk.append(("조정 필요 단위의 근거 빈칸 (행)", u_noreason))

    # 처음 내보낸 단위(test80_unit_compare.csv)와 영상별 행 수·일치 단위 코드 비교
    # export_disagreements_xlsx.py와 같은 기준: 조정 대상 영상의 단위 전체가 시트에 들어갔다.
    ok_types = {"같은 코드", "나눔 차이 (같은 코드)"}
    orig_all, orig_agree, orig_codes = Counter(), Counter(), defaultdict(set)
    for u in read_csv(a.unit_compare):
        vid = u["id"]
        if vid not in no:
            continue
        orig_all[vid] += 1
        flag = u["type"] not in ok_types or "?" in (u["code_wonseok"], u["code_awon"])
        if not flag:
            orig_agree[vid] += 1
            c = code1(u["code_wonseok"]) or code1(u["code_awon"])
            if c in ("P", "N", "D"):
                orig_codes[vid].add(c)
    sheet_all, sheet_agree, sheet_codes = Counter(), Counter(), defaultdict(set)
    for _, r in urows:
        vid = s(r["id"])
        sheet_all[vid] += 1
        if s(r["조정 필요"]) != "예":
            sheet_agree[vid] += 1
            c = code1(r["원석 코드"]) or code1(r["아원 코드"])
            if c in ("P", "N", "D"):
                sheet_codes[vid].add(c)
    fewer = [no[v] for v in no if sheet_all[v] < orig_all[v]]
    more = [no[v] for v in no if sheet_all[v] > orig_all[v]]
    fewer_agree = [no[v] for v in no if sheet_agree[v] < orig_agree[v]]
    lost_code = [no[v] for v in no if orig_codes[v] - sheet_codes[v]]
    err.append(("두 코더가 일치했던 단위의 코드가 시트에서 사라진 영상 (행 삭제·조정 필요 표시 변경 확인)", lost_code))
    chk.append((f"단위 행이 처음보다 줄어든 영상 (처음 {sum(orig_all.values())}행 → 지금 {len(urows)}행). 지운 행이 다른 행에 합쳐졌는지 확인", fewer))
    chk.append(("그중 두 코더가 일치했던 단위 행이 줄어든 영상", fewer_agree))
    chk.append(("단위 행이 처음보다 늘어난 영상 (단위 나눔·합의 표현 추가면 문제없음)", more))

    mismatch = []
    for vid, f in final.items():
        cs = unit_codes.get(vid, set())
        if any(int(c in cs) != f[c] for c in LAB3):
            mismatch.append(no[vid])
    err.append(("영상 정답 P/N/D가 의미단위 합의 코드로 만든 라벨과 다름", mismatch))

    # ---------- 3. 확인할 것 ----------
    flipped = []
    for vid, f in final.items():
        v = vc[vid]
        for c in LAB3:
            w, aw = int(float(v[f"has_{c}_wonseok"])), int(float(v[f"has_{c}_awon"]))
            if w == aw and f[c] != w:
                flipped.append(no[vid])
    chk.append(("두 코더가 같았던 라벨을 정답에서 바꾼 영상 (근거 확인)", flipped))

    v14_v = [r["번호"] for _, r in vrows if any(w in s(r["근거(코드북 v1.3 규칙)"]) for w in V14_WORDS)]
    v14_u = [row for row, r in urows if any(w in s(r["근거"]) for w in V14_WORDS)]
    chk.append((f"근거에 v1.4 후보 기준 낱말({'·'.join(V14_WORDS)})이 나오는 영상 — v1.3으로 판정했는지 확인", v14_v))
    chk.append(("같은 낱말이 나오는 의미단위 근거 (행)", v14_u))

    # 같은(비슷한) 표현, 다른 코드
    groups = []
    used = set()
    for i in range(len(units)):
        if i in used:
            continue
        g = [i]
        for j in range(i + 1, len(units)):
            if j in used:
                continue
            ti, tj = units[i][2], units[j][2]
            if ti == tj or (min(len(ti), len(tj)) >= 4 and SequenceMatcher(None, ti, tj).ratio() >= SIM_MIN):
                g.append(j)
        if len({units[k][3] for k in g}) > 1:
            used.update(g)
            groups.append(" / ".join(f"행{units[k][0]}={units[k][3]}" for k in g))
    chk.append((f"같거나 비슷한(유사도 ≥ {SIM_MIN}) 표현에 다른 코드가 붙은 묶음", groups))

    # ---------- 4. 보고 수치 ----------
    # 정답지 전체(조정 영상 + 두 코더 일치 영상)
    gold = {}
    for vid, v in vc.items():
        if vid in final:
            gold[vid] = final[vid]
        elif vid not in no:
            gold[vid] = {c: int(float(v[f"has_{c}_wonseok"])) for c in LAB3}
    coder = {w: {vid: {c: int(float(v[f"has_{c}_{w}"])) for c in LAB3} for vid, v in vc.items()}
             for w in ("wonseok", "awon")}

    lines = ["**최종 판정이 각 코더와 같은 비율** (두 코더가 갈린 라벨만, 방법론 4.4절)", "",
             "| 라벨 | 갈린 영상 | 원석과 같음 | 아원과 같음 |", "|---|---|---|---|"]
    for c in LAB3:
        split = [vid for vid in final if coder["wonseok"][vid][c] != coder["awon"][vid][c]]
        ws_ = sum(final[v][c] == coder["wonseok"][v][c] for v in split)
        lines.append(f"| {c} | {len(split)} | {pct(ws_, len(split))} | {pct(len(split) - ws_, len(split))} |")
    tri = Counter()
    for vid, f in final.items():
        sw, sa = f == coder["wonseok"][vid], f == coder["awon"][vid]
        tri["둘 다와 같음(?만 정리)" if sw and sa else "원석과 같음" if sw else "아원과 같음" if sa else "제3안"] += 1
    lines += ["", f"영상 전체 판정(P·N·D 묶음) 기준, 조정 영상 {len(final)}개: "
              + ", ".join(f"{k} {v}" for k, v in tri.items()), ""]

    party = defaultdict(list)
    for vid in gold:
        party[vc[vid]["party"]].append(vid)
    lines += ["**게시 정당별 D 포함 영상** (칸이 작아 검정은 하지 않음. 한 코더만 특정 정당에 D가 몰렸는지, 정답지가 어느 쪽을 따랐는지 보는 용도)", "",
              "| 정당 | 영상 | 원석 D | 아원 D | 정답 D |", "|---|---|---|---|---|"]
    for p in sorted(party):
        ids = party[p]
        lines.append(f"| {p} | {len(ids)} | {sum(coder['wonseok'][i]['D'] for i in ids)} | "
                     f"{sum(coder['awon'][i]['D'] for i in ids)} | {sum(gold[i]['D'] for i in ids)} |")

    half = len(vcomp) // 2
    first = [v["id"] for v in vcomp[:half] if v["id"] in gold]
    second = [v["id"] for v in vcomp[half:] if v["id"] in gold]
    lines += ["", "**코딩 순서 앞·뒤 반 D 비율** (코더가 시트 순서대로 코딩했다고 가정. 기준 이동 점검)", "",
              "| | 원석 D | 아원 D | 정답 D | 아원 D였는데 정답 D 아님 |", "|---|---|---|---|---|"]
    for name, ids in (("앞 반", first), ("뒤 반", second)):
        aw_d = [i for i in ids if coder["awon"][i]["D"]]
        lines.append(f"| {name} ({len(ids)}) | {sum(coder['wonseok'][i]['D'] for i in ids)} | {len(aw_d)} | "
                     f"{sum(gold[i]['D'] for i in ids)} | {pct(sum(1 for i in aw_d if not gold[i]['D']), len(aw_d))} |")
    rep = lines

    # ---------- 출력 ----------
    n_err = sum(1 for _, xs in err if xs)
    n_chk = sum(1 for _, xs in chk if xs)
    md = ["# 테스트 80 조정 시트 점검", "",
          f"`scripts/check_adjudication_test80.py`. 점검 파일 `{a.gold.name}`. 조정 영상 {len(no)}개, 의미단위 {len(urows)}행. "
          "영상 ID·원문·판단 이유는 싣지 않음. 번호 = 영상_불일치 시트 '번호', 행 = 의미단위 시트 엑셀 행.", "",
          f"요약: **오류 {n_err}건**(고쳐야 함), 확인 {n_chk}건(사람이 판단)", "", "## 1. 오류 (고쳐야 함)", ""]
    md += [f"- {'❌' if xs else '✅'} {name}: {nums(xs)}" for name, xs in err]
    md += ["", "## 2. 확인 (사람이 판단)", ""]
    for name, xs in chk:
        if name.startswith("같거나 비슷한") and xs:
            md.append(f"- ⚠️ {name}: {len(xs)}묶음")
            md += [f"  - {g}" for g in xs]
        else:
            md.append(f"- {'⚠️' if xs else '✅'} {name}: {nums(xs)}")
    md += ["", "## 3. 보고 수치", ""] + rep + [""]
    text = "\n".join(md)
    a.out.write_text(text, encoding="utf-8")
    print(text)
    print(f"\n저장: {a.out}")


if __name__ == "__main__":
    main()
