"""두 코더 시트를 비교해 일치도와 불일치 목록을 만든다.
  --set pilot (기본): 시험 코딩 1회차 30개. κ는 진단용
  --set test        : 테스트 80개. κ는 보고용. 불일치 목록은 정답지 확정(조정) 회의용

입력 : pilot = data/coding/round1/coding_pilot_r1_{wonseok,awon}.xlsx
       test  = data/coding/test80/coding_test80_{wonseok,awon}_AI입력금지.xlsx (구글 시트에서 xlsx로 내려받은 것)
       data/coding_sample_276.csv (구간·정당)
출력 : output/{pilot_r1|test80}/{prefix}_agreement.csv 라벨별 일치율, Cohen κ, Krippendorff α, 코더별 '있음' 비율
       output/{pilot_r1|test80}/{prefix}_video_compare.csv 영상별 두 코더의 has_* 비교
       output/{pilot_r1|test80}/{prefix}_unit_compare.csv 의미 단위 짝맞추기 결과 (같은 표현을 둘 다 잡았나, 코드가 같나)
       output/{pilot_r1|test80}/{prefix}_disagreements.md 토론 회의용 목록
실행 : python -I scripts/compare_pilot.py [--set pilot|test]
       test는 두 코더가 모두 제출한 뒤에만 실행한다 (블라인드)

규칙
  - 코딩 시트를 직접 읽는다 (영상집계 수식이 깨져도 영향 없음). 블록 위치: 머리줄 r = "영상 ID" 줄 - 1, 입력 행 r+13 ~ r+32
  - 분류 값은 첫 글자로 읽는다: P (+) → P, N (-) → N, D (/) → D, ? → ?
  - 영상 단위 라벨: has_P / has_N / has_D (해당 코드가 1줄 이상), has_Q (? 1줄 이상),
    unclassified (P·N·D·? 모두 없음), has_attack (N·D·? 중 하나 이상 = N과 D를 합친 공격 여부)
  - 의미 단위 짝: 공백·문장부호를 뺀 문자열이 한쪽에 포함되거나 유사도 0.5 이상이면 같은 단위로 본다 (유사도 높은 순으로 1:1)
"""
import argparse
import csv
import re
from difflib import SequenceMatcher
from pathlib import Path

import openpyxl

CODERS = ["wonseok", "awon"]
KO = {"wonseok": "원석", "awon": "아원"}
N_UNITS = 20
SETS = {
    "pilot": {"n": 30, "sheet": "data/coding/round1/coding_pilot_r1_{c}.xlsx", "prefix": "pilot_r1",
              "name": "시험 코딩 1회차", "use": "시험 코딩 κ는 **진단용**이며 보고용 신뢰도가 아니다"},
    "test": {"n": 80, "sheet": "data/coding/test80/coding_test80_{c}_AI입력금지.xlsx", "prefix": "test80",
             "name": "테스트 80개", "use": "이 κ는 **보고용**이다 (방법론 6장 기준: 라벨마다 α ≥ .667, 목표 .800)"},
}
LABELS = ["has_P", "has_N", "has_D", "has_Q", "has_attack", "unclassified"]


def code_of(v):
    if v is None:
        return ""
    s = str(v).strip()
    return s[0].upper() if s else ""


def minutes_of(v):
    """'6:30', '8분 7초', 3, '3' → 분(소수)"""
    if v is None or str(v).strip() == "":
        return None
    s = str(v).strip()
    m = re.match(r"^(\d+)\s*[:분]\s*(\d+)?\s*초?$", s)
    if m:
        return int(m.group(1)) + int(m.group(2) or 0) / 60
    try:
        return float(s)
    except ValueError:
        return None


def read_sheet(path, n_blocks):
    ws = openpyxl.load_workbook(path, data_only=True)["코딩"]
    vids = {}
    # 블록 머리줄 = ' 영상 ID' 줄 바로 위. 시트마다 첫 블록 위치가 달라(1회차 3행, 테스트 4행) 고정값 대신 찾는다
    heads = [rr - 1 for rr in range(1, ws.max_row + 1) if ws.cell(rr, 1).value == "영상 ID"]
    assert len(heads) == n_blocks, f"{path}: 영상 블록 {len(heads)}개 (기대 {n_blocks})"
    for k, r in enumerate(heads):
        vid = ws.cell(r + 1, 2).value
        units = []
        for rr in range(r + 13, r + 13 + N_UNITS):
            q, c, m = ws.cell(rr, 1).value, ws.cell(rr, 2).value, ws.cell(rr, 3).value
            if (q in (None, "")) and (c in (None, "")):
                continue
            units.append({"row": rr - (r + 12), "quote": "" if q is None else str(q).strip(),
                          "code": code_of(c), "memo": "" if m is None else str(m).strip()})
        vids[vid] = {"order": k + 1, "title": ws.cell(r + 6, 1).value, "status": ws.cell(r + 3, 3).value,
                     "minutes": minutes_of(ws.cell(r + 4, 2).value), "units": units}
    return vids


def video_labels(units):
    codes = {u["code"] for u in units if u["quote"]}
    lab = {"has_P": "P" in codes, "has_N": "N" in codes, "has_D": "D" in codes, "has_Q": "?" in codes}
    lab["has_attack"] = lab["has_N"] or lab["has_D"] or lab["has_Q"]
    lab["unclassified"] = not (codes & {"P", "N", "D", "?"})
    return {k: int(v) for k, v in lab.items()}


def kappa_alpha(a, b):
    n = len(a)
    po = sum(x == y for x, y in zip(a, b)) / n
    pa, pb = sum(a) / n, sum(b) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    kappa = (po - pe) / (1 - pe) if pe < 1 else float("nan")
    # Krippendorff α (명목, 코더 2명, 결측 없음)
    vals = a + b
    p1 = sum(vals) / (2 * n)
    de = 2 * p1 * (1 - p1) * (2 * n) / (2 * n - 1)
    do = sum(x != y for x, y in zip(a, b)) / n
    alpha = 1 - do / de if de > 0 else float("nan")
    return po, kappa, alpha, pa, pb


def norm(s):
    return re.sub(r"[\s\W_]+", "", s or "")


def match_units(ua, ub):
    pairs = []
    for i, x in enumerate(ua):
        for j, y in enumerate(ub):
            nx, ny = norm(x["quote"]), norm(y["quote"])
            if not nx or not ny:
                continue
            contain = nx in ny or ny in nx
            ratio = SequenceMatcher(None, nx, ny).ratio()
            if contain or ratio >= 0.5:
                pairs.append((1.0 if contain else ratio, i, j))
    pairs.sort(reverse=True)
    used_a, used_b, out = set(), set(), []
    for s, i, j in pairs:
        if i in used_a or j in used_b:
            continue
        used_a.add(i), used_b.add(j)
        out.append((i, j, s))
    return out, [i for i in range(len(ua)) if i not in used_a], [j for j in range(len(ub)) if j not in used_b]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(SETS), default="pilot")
    cfg = SETS[ap.parse_args().set]
    pre = cfg["prefix"]
    data = {c: read_sheet(cfg["sheet"].format(c=c), cfg["n"]) for c in CODERS}
    meta = {r["id"]: r for r in csv.DictReader(open("data/coding_sample_276.csv", encoding="utf-8-sig"))}
    ids = sorted(data["wonseok"], key=lambda v: (meta[v]["period"], meta[v]["party"], v))
    assert set(ids) == set(data["awon"]) and len(ids) == cfg["n"], "두 시트의 영상이 다름"

    out = Path("output") / pre
    out.mkdir(parents=True, exist_ok=True)

    # 영상 단위
    vrows, lab = [], {c: {} for c in CODERS}
    for v in ids:
        row = {"id": v, "period": meta[v]["period"], "party": meta[v]["party"]}
        for c in CODERS:
            lab[c][v] = video_labels(data[c][v]["units"])
            row[f"n_units_{c}"] = sum(1 for u in data[c][v]["units"] if u["quote"])
            for k in LABELS:
                row[f"{k}_{c}"] = lab[c][v][k]
        row["disagree"] = ";".join(k for k in LABELS if lab["wonseok"][v][k] != lab["awon"][v][k])
        vrows.append(row)
    with open(out / f"{pre}_video_compare.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(vrows[0]))
        w.writeheader()
        w.writerows(vrows)

    arows = []
    for k in LABELS:
        a = [lab["wonseok"][v][k] for v in ids]
        b = [lab["awon"][v][k] for v in ids]
        po, ka, al, pa, pb = kappa_alpha(a, b)
        arows.append({"label": k, "n": len(ids), "agree": round(po, 3), "kappa": round(ka, 3), "alpha": round(al, 3),
                      "rate_wonseok": round(pa, 3), "rate_awon": round(pb, 3)})
    with open(out / f"{pre}_agreement.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(arows[0]))
        w.writeheader()
        w.writerows(arows)

    # 의미 단위
    urows = []
    for v in ids:
        ua = [u for u in data["wonseok"][v]["units"] if u["quote"]]
        ub = [u for u in data["awon"][v]["units"] if u["quote"]]
        pairs, only_a, only_b = match_units(ua, ub)
        for i, j, s in pairs:
            urows.append({"id": v, "type": "같은 코드" if ua[i]["code"] == ub[j]["code"] else "코드 다름",
                          "sim": round(s, 2), "quote_wonseok": ua[i]["quote"], "code_wonseok": ua[i]["code"],
                          "memo_wonseok": ua[i]["memo"], "quote_awon": ub[j]["quote"], "code_awon": ub[j]["code"],
                          "memo_awon": ub[j]["memo"]})
        def inside(q, others):
            """짝이 안 맞은 단위가 상대 코더의 다른 단위 안에 들어 있으면(단위를 다르게 나눈 것) 그 단위를 돌려준다"""
            nq = norm(q)
            for o in others:
                no = norm(o["quote"])
                if nq and no and (nq in no or no in nq or SequenceMatcher(None, nq, no).find_longest_match().size >= max(8, len(nq) // 2)):
                    return o
            return None
        for i in list(only_a):
            o = inside(ua[i]["quote"], ub)
            if o:
                only_a.remove(i)
                urows.append({"id": v, "type": "나눔 차이" + (" (같은 코드)" if o["code"] == ua[i]["code"] else " (코드 다름)"),
                              "sim": "", "quote_wonseok": ua[i]["quote"], "code_wonseok": ua[i]["code"],
                              "memo_wonseok": ua[i]["memo"], "quote_awon": "(겹치는 단위) " + o["quote"], "code_awon": o["code"],
                              "memo_awon": ""})
        for j in list(only_b):
            o = inside(ub[j]["quote"], ua)
            if o:
                only_b.remove(j)
                urows.append({"id": v, "type": "나눔 차이" + (" (같은 코드)" if o["code"] == ub[j]["code"] else " (코드 다름)"),
                              "sim": "", "quote_wonseok": "(겹치는 단위) " + o["quote"], "code_wonseok": o["code"],
                              "memo_wonseok": "", "quote_awon": ub[j]["quote"], "code_awon": ub[j]["code"],
                              "memo_awon": ub[j]["memo"]})
        for i in only_a:
            urows.append({"id": v, "type": "원석만", "sim": "", "quote_wonseok": ua[i]["quote"], "code_wonseok": ua[i]["code"],
                          "memo_wonseok": ua[i]["memo"], "quote_awon": "", "code_awon": "", "memo_awon": ""})
        for j in only_b:
            urows.append({"id": v, "type": "아원만", "sim": "", "quote_wonseok": "", "code_wonseok": "", "memo_wonseok": "",
                          "quote_awon": ub[j]["quote"], "code_awon": ub[j]["code"], "memo_awon": ub[j]["memo"]})
    with open(out / f"{pre}_unit_compare.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(urows[0]))
        w.writeheader()
        w.writerows(urows)

    # 토론용 문서
    from collections import Counter
    ut = Counter(r["type"] for r in urows)
    mins = {c: [data[c][v]["minutes"] for v in ids if data[c][v]["minutes"] is not None] for c in CODERS}
    md = [f"# {cfg['name']} 불일치 목록 (토론용)", "",
          f"`scripts/compare_pilot.py{'' if pre == 'pilot_r1' else ' --set test'}`로 생성. {cfg['use']}.", ""]
    if pre == "pilot_r1":
        md += ["## 0. 회의 안건 (2026-12-05 정리, 결과를 보고 쓴 요약)", "",
          "1. **단위 나누기**: 아원 116개, 원석 70개. 차이 대부분(51개)은 같은 문장을 몇 단위로 끊었는지의 차이이고, 그중 44개는 코드가 같음. "
          "영상 포함률을 지표로 쓰면 영향이 거의 없고, 의미 단위 구성비를 쓰면 '어디서 끊나' 규칙이 필요함 → **지표 결정과 함께 정할 것**",
          "2. **`?` 사용 범위**: 코드북은 `?`를 N과 D 사이 보류로만 정의했지만, P인지 N인지 애매할 때와 대상이 불분명할 때도 썼음. "
          "`?`를 N/D 전용으로 둘지, '판단 보류' 전체로 넓힐지 정할 것 (has_Q κ가 음수인 이유)",
          "3. **Dirty 경계**: has_D κ .42. '내란수괴', '도둑입법·악법', '부패', '윤어게인' 같은 낙인어가 D인지 N인지 갈림. "
          "낙인어 목록 + '사실 주장에 붙은 평가어는 N, 인격·집단 비하·조롱은 D' 같은 규칙 후보",
          "4. **한 단위에 홍보와 공격이 섞인 문장**: 원석 P / 아원 D처럼 갈린 경우. 문장을 나눌지, 더 강한 쪽(D > N > P)으로 볼지 정할 것",
          "5. **'자기'의 범위 (Q1)**: 조국혁신당 채널이 이재명 지지를 호소하는 경우 등 연대 후보·연대 정당 홍보를 P로 볼지",
          "6. **기록**: 아원 시트는 검토 상태가 모두 '미완료', 소요 시간이 비어 있음. 보고서의 코딩 시간 보고에 필요하니 대략이라도 채우기", ""]
    md += [f"## 1. 영상 단위 일치도 (n = {len(ids)})", "",
          "| 라벨 | 일치율 | κ | α | 원석 '있음' | 아원 '있음' |", "|---|---|---|---|---|---|"]
    for r in arows:
        md.append(f"| {r['label']} | {r['agree']:.2f} | {r['kappa']:.2f} | {r['alpha']:.2f} | {r['rate_wonseok']:.2f} | {r['rate_awon']:.2f} |")
    md += ["", "- has_attack = N·D·? 중 하나라도 있음 (N과 D 구분 없이 공격 여부만 본 것)",
           "- unclassified = P·N·D·? 가 하나도 없음", "",
           "## 2. 의미 단위 짝맞추기", "",
           f"- 짝이 맞은 단위: {ut['같은 코드'] + ut['코드 다름']}개 (같은 코드 {ut['같은 코드']}, 코드 다름 {ut['코드 다름']})",
           f"- 단위를 다르게 나눔(한쪽 단위가 상대 단위 안에 들어감): {ut['나눔 차이 (같은 코드)'] + ut['나눔 차이 (코드 다름)']}개 (같은 코드 {ut['나눔 차이 (같은 코드)']}, 코드 다름 {ut['나눔 차이 (코드 다름)']})",
           f"- 한쪽만 잡은 단위(상대가 메시지로 보지 않음): 원석만 {ut['원석만']}개 / 아원만 {ut['아원만']}개",
           f"- 코더별 단위 수: 원석 {sum(r['n_units_wonseok'] for r in vrows)}, 아원 {sum(r['n_units_awon'] for r in vrows)}", "",
           "## 3. 기록 상태", ""]
    for c in CODERS:
        st = Counter(data[c][v]["status"] for v in ids)
        m = mins[c]
        md.append(f"- {KO[c]}: 상태 {dict(st)}, 소요 시간 기록 {len(m)}개"
                  + (f", 평균 {sum(m) / len(m):.1f}분, 중앙값 {sorted(m)[len(m) // 2]:.1f}분" if m else ""))
    md += ["", "## 4. 영상별 목록 (불일치·?·한쪽만 잡은 단위가 있는 영상)", ""]
    for v in ids:
        rows_v = [r for r in urows if r["id"] == v]
        vr = next(r for r in vrows if r["id"] == v)
        flag = vr["disagree"] or any(r["type"] not in ("같은 코드", "나눔 차이 (같은 코드)") for r in rows_v) or any("?" in (r["code_wonseok"], r["code_awon"]) for r in rows_v)
        if not flag:
            continue
        pl = {"1": "1구간", "2": "2구간", "3": "3구간", "4": "4구간", "5": "5구간"}[meta[v]["period"]]
        md += [f"### {v} | {meta[v]['party']} | {pl} | 원석 {data['wonseok'][v]['order']:02d}번 · 아원 {data['awon'][v]['order']:02d}번",
               f"제목: {data['wonseok'][v]['title']}", "",
               f"- 영상 단위 불일치: {vr['disagree'] or '없음'}", "",
               "| 구분 | 원석 | 아원 |", "|---|---|---|"]
        for r in rows_v:
            def cell(q, c, m):
                if not q:
                    return "–"
                q = q.replace("|", "/").replace("\n", " ")
                m = m.replace("|", "/").replace("\n", " ")
                return f"**{c}** {q[:120]}{'…' if len(q) > 120 else ''}" + (f"<br>이유: {m[:120]}{'…' if len(m) > 120 else ''}" if m else "")
            md.append(f"| {r['type']} | {cell(r['quote_wonseok'], r['code_wonseok'], r['memo_wonseok'])} | {cell(r['quote_awon'], r['code_awon'], r['memo_awon'])} |")
        md += (["", "- 토론 결과:", "- 경계 사례 규칙 후보:", ""] if pre == "pilot_r1" else
               ["", "- 정답(합의한 단위와 코드, ?는 N 또는 D로):", "- 근거(코드북 v1.3 해당 규칙):", ""])
    (out / f"{pre}_disagreements.md").write_text("\n".join(md), encoding="utf-8")
    for r in arows:
        print(r)
    print(dict(ut))


if __name__ == "__main__":
    main()
