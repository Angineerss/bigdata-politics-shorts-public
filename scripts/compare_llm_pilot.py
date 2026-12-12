"""LLM 결과를 시험 코딩 1회차 두 코더 판정과 비교한다 (진단용).

입력 : output/llm/llm_videos_{tag}.csv, llm_units_{tag}.csv  (llm_classify.py export 결과)
       data/coding/round1/coding_pilot_r1_{wonseok,awon}.xlsx
출력 : output/llm/{tag}_vs_coders_agreement.csv  라벨별 일치율·κ·α (원석–아원, LLM–원석, LLM–아원)
       output/llm/{tag}_vs_coders_videos.csv     영상별 세 판정
       output/llm/{tag}_vs_coders_units.csv      LLM 단위와 코더 단위 짝맞추기
       output/llm/{tag}_vs_coders.md             요약과 불일치 영상 목록
실행 : python -I scripts/compare_llm_pilot.py [--tag pilot_cli]

주의
  - 시험 1회차는 코드북 v1.3 동결 전 코딩이고(코더는 ? 사용), 프롬프트·코드북 예시 개발에 쓴 자료다.
    여기서 나온 수치는 보고용 성능이 아니라 설정 점검용이다. 보고용은 테스트 80.
  - 영상 라벨: 코더 has_attack = N·D·? 하나 이상 (compare_pilot.py와 같음), LLM has_attack = N 또는 D.
    has_D는 코더의 ?를 넣지 않는다. LLM은 ?가 없다.
  - 테스트 80 파일은 읽지 않는다.
"""
import argparse
import csv
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compare_pilot import CODERS, KO, kappa_alpha, match_units, read_sheet, video_labels  # noqa: E402

LABELS = ["has_P", "has_N", "has_D", "has_attack", "unclassified"]
OUT = Path("output/llm")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default="pilot_cli")
    tag = ap.parse_args().tag

    coders = {c: read_sheet(f"data/coding/round1/coding_pilot_r1_{c}.xlsx", 30) for c in CODERS}
    llm_v = {r["id"]: r for r in csv.DictReader(open(OUT / f"llm_videos_{tag}.csv", encoding="utf-8-sig"))}
    llm_u = {}
    for r in csv.DictReader(open(OUT / f"llm_units_{tag}.csv", encoding="utf-8-sig")):
        llm_u.setdefault(r["id"], []).append({"quote": r["quote"], "code": r["code"], "memo": r["reason"],
                                              "review": r["review"]})
    ids = sorted(coders["wonseok"], key=lambda v: (llm_v[v]["period"], llm_v[v]["party"], v))
    assert set(ids) == set(llm_v), "LLM 결과와 시험 1회차 영상이 다름"

    lab = {c: {v: video_labels(coders[c][v]["units"]) for v in ids} for c in CODERS}
    lab["llm"] = {}
    for v in ids:
        r = llm_v[v]
        d = {k: int(r[k]) for k in ("has_P", "has_N", "has_D", "unclassified")}
        d["has_attack"] = int(d["has_N"] or d["has_D"])
        lab["llm"][v] = d
    name = {"wonseok": "원석", "awon": "아원", "llm": "LLM"}
    pairs = [("wonseok", "awon"), ("llm", "wonseok"), ("llm", "awon")]

    arows = []
    for k in LABELS:
        row = {"label": k}
        for a, b in pairs:
            po, ka, al, _, _ = kappa_alpha([lab[a][v][k] for v in ids], [lab[b][v][k] for v in ids])
            p = f"{a}_{b}"
            row[f"agree_{p}"], row[f"kappa_{p}"], row[f"alpha_{p}"] = round(po, 3), round(ka, 3), round(al, 3)
        for c in ("wonseok", "awon", "llm"):
            row[f"rate_{c}"] = round(sum(lab[c][v][k] for v in ids) / len(ids), 3)
        # 두 코더가 같은 영상만: LLM이 그 합의와 같은 비율
        agreed = [v for v in ids if lab["wonseok"][v][k] == lab["awon"][v][k]]
        row["n_coders_agree"] = len(agreed)
        row["llm_matches_agreed"] = round(sum(lab["llm"][v][k] == lab["wonseok"][v][k] for v in agreed) / len(agreed), 3) if agreed else ""
        arows.append(row)
    with open(OUT / f"{tag}_vs_coders_agreement.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(arows[0]))
        w.writeheader()
        w.writerows(arows)

    vrows = []
    for v in ids:
        row = {"id": v, "period": llm_v[v]["period"], "party": llm_v[v]["party"]}
        for c in ("wonseok", "awon", "llm"):
            row[f"codes_{c}"] = "".join(f"{k[4]}" for k in ("has_P", "has_N", "has_D") if lab[c][v][k]) or "-"
        row["q_wonseok"] = lab["wonseok"][v]["has_Q"]
        row["q_awon"] = lab["awon"][v]["has_Q"]
        row["llm_review"] = llm_v[v]["n_review"]
        row["llm_vs_both"] = ";".join(k for k in LABELS if lab["wonseok"][v][k] == lab["awon"][v][k] != lab["llm"][v][k])
        row["coders_split"] = ";".join(k for k in LABELS if lab["wonseok"][v][k] != lab["awon"][v][k])
        vrows.append(row)
    with open(OUT / f"{tag}_vs_coders_videos.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(vrows[0]))
        w.writeheader()
        w.writerows(vrows)

    urows, ustat = [], {c: Counter() for c in CODERS}
    for v in ids:
        ul = llm_u.get(v, [])
        for c in CODERS:
            uc = [u for u in coders[c][v]["units"] if u["quote"]]
            pr, only_l, only_c = match_units(ul, uc)
            for i, j, s in pr:
                t = "같은 코드" if ul[i]["code"] == uc[j]["code"] else "코드 다름"
                ustat[c][t] += 1
                ustat[c][f"{uc[j]['code']}→{ul[i]['code']}"] += 1
                urows.append({"id": v, "coder": name[c], "type": t, "sim": round(s, 2), "code_coder": uc[j]["code"],
                              "code_llm": ul[i]["code"], "quote_coder": uc[j]["quote"], "quote_llm": ul[i]["quote"],
                              "memo_coder": uc[j]["memo"], "reason_llm": ul[i]["memo"]})
            ustat[c]["LLM만"] += len(only_l)
            ustat[c]["코더만"] += len(only_c)
            for i in only_l:
                urows.append({"id": v, "coder": name[c], "type": "LLM만", "sim": "", "code_coder": "", "code_llm": ul[i]["code"],
                              "quote_coder": "", "quote_llm": ul[i]["quote"], "memo_coder": "", "reason_llm": ul[i]["memo"]})
            for j in only_c:
                urows.append({"id": v, "coder": name[c], "type": "코더만", "sim": "", "code_coder": uc[j]["code"], "code_llm": "",
                              "quote_coder": uc[j]["quote"], "quote_llm": "", "memo_coder": uc[j]["memo"], "reason_llm": ""})
    with open(OUT / f"{tag}_vs_coders_units.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(urows[0]))
        w.writeheader()
        w.writerows(urows)

    md = [f"# LLM({tag}) vs 시험 1회차 코더 (진단용)", "",
          "`scripts/compare_llm_pilot.py`로 생성. 시험 1회차는 v1.3 동결 전 코딩이고 프롬프트 개발 자료라 **보고용 성능이 아니다**.", "",
          f"## 1. 영상 단위 (n = {len(ids)})", "",
          "| 라벨 | 원석–아원 κ | LLM–원석 κ | LLM–아원 κ | 두 코더 같은 영상 중 LLM 일치 | 원석 / 아원 / LLM '있음' |",
          "|---|---|---|---|---|---|"]
    for r in arows:
        md.append(f"| {r['label']} | {r['kappa_wonseok_awon']:.2f} ({r['agree_wonseok_awon']:.2f}) | "
                  f"{r['kappa_llm_wonseok']:.2f} ({r['agree_llm_wonseok']:.2f}) | {r['kappa_llm_awon']:.2f} ({r['agree_llm_awon']:.2f}) | "
                  f"{r['llm_matches_agreed']:.2f} ({r['n_coders_agree']}개) | "
                  f"{r['rate_wonseok']:.2f} / {r['rate_awon']:.2f} / {r['rate_llm']:.2f} |")
    md += ["", "괄호 = 일치율. κ가 nan이면 한쪽이 모두 같은 값.", "",
           "## 2. 의미 단위", "",
           f"- 단위 수: 원석 {sum(len([u for u in coders['wonseok'][v]['units'] if u['quote']]) for v in ids)}, "
           f"아원 {sum(len([u for u in coders['awon'][v]['units'] if u['quote']]) for v in ids)}, LLM {sum(len(x) for x in llm_u.values())}"]
    for c in CODERS:
        s = ustat[c]
        trans = ", ".join(f"{k} {n}" for k, n in sorted(s.items()) if "→" in k and k[0] != k[-1])
        md.append(f"- LLM–{KO[c]}: 짝 {s['같은 코드'] + s['코드 다름']} (같은 코드 {s['같은 코드']}, 다름 {s['코드 다름']}), "
                  f"LLM만 {s['LLM만']}, {KO[c]}만 {s['코더만']}. 코드가 다른 짝(코더→LLM): {trans or '없음'}")
    md += ["", "## 3. 두 코더가 같은데 LLM만 다른 영상", ""]
    for r in vrows:
        if r["llm_vs_both"]:
            md.append(f"- `{r['id']}` {r['party']} {r['period']}구간: {r['llm_vs_both']} | 원석 {r['codes_wonseok']}, 아원 {r['codes_awon']}, LLM {r['codes_llm']}")
    md += ["", "## 4. 두 코더가 갈린 영상의 LLM 판정", ""]
    for r in vrows:
        if r["coders_split"]:
            md.append(f"- `{r['id']}` {r['party']} {r['period']}구간: {r['coders_split']} | 원석 {r['codes_wonseok']}{'?' if r['q_wonseok'] else ''}, "
                      f"아원 {r['codes_awon']}{'?' if r['q_awon'] else ''}, LLM {r['codes_llm']}")
    (OUT / f"{tag}_vs_coders.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md[:16 + len(LABELS)]))


if __name__ == "__main__":
    main()
