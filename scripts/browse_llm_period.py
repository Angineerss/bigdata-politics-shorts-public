"""선거 구간 3,520개 LLM 분류 결과를 사람이 직접 훑어보는 도구

입력 : output/llm/llm_videos_period_all.csv, output/llm/llm_units_period_all.csv, data/shorts_all.csv(제목·조회수)
두 가지 방식
  1) 엑셀로 내보내기 (기본)
     python -I scripts/browse_llm_period.py
     → output/llm/llm_period_browse.xlsx
        - 영상      : 영상 1개 = 1행. 구간·정당·채널·제목·조회수·P/N/D 포함 여부·단위 수·review 수·링크
        - 의미단위  : 단위 1개 = 1행. 영상 정보 + 표현(quote)·코드·대상(target)·이유(reason)·review·출처
        - 정당별    : 구간 × 정당 영상 수, P/N/D 포함률, 단위 구성비 (R/13과 같은 정의)
       첫 행에 필터가 있어 엑셀에서 정당·구간·코드·review로 골라 볼 수 있다
  2) 터미널에서 바로 사례 보기
     python -I scripts/browse_llm_period.py --show 10 --code D --party 국민의힘 --period 4
     python -I scripts/browse_llm_period.py --show 5 --code N --review       (review 1 단위만)
     python -I scripts/browse_llm_period.py --show 5 --sort views            (조회수 높은 순)
     python -I scripts/browse_llm_period.py --id <영상ID>                   (한 영상의 모든 단위)
     조건에 맞는 단위를 무작위(--seed)로 또는 조회수 순으로 골라 영상 제목·표현·이유를 보여 준다

이 도구는 결과를 보기만 하고 아무 파일도 고치지 않는다 (엑셀 파일 하나만 새로 씀).
"""
import argparse
import csv
import random
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LLM_DIR = ROOT / "output" / "llm"
PARTIES = ["더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당"]
CODE_KO = {"P": "자기홍보", "N": "시민적 비판", "D": "비시민적 공격"}


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load():
    videos = {r["id"]: r for r in read_csv(LLM_DIR / "llm_videos_period_all.csv")}
    meta = {}
    for r in read_csv(ROOT / "data" / "shorts_all.csv"):
        if r["id"] in videos:
            meta[r["id"]] = {"title": r.get("title", ""), "views": int(float(r.get("view_count") or 0))}
    units = defaultdict(list)
    for u in read_csv(LLM_DIR / "llm_units_period_all.csv"):
        units[u["id"]].append(u)
    for us in units.values():
        us.sort(key=lambda u: int(u.get("unit_index") or 0))
    return videos, meta, units


def link(vid):
    return f"https://youtube.com/shorts/{vid}"


# ---------- 엑셀 ----------
def export_xlsx(videos, meta, units, out):
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill

    fill = {"P": "DDEBF7", "N": "FFF2CC", "D": "F8CBAD"}
    wb = openpyxl.Workbook()

    def sheet(ws, head, rows, widths, code_col=None):
        ws.append(head)
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append(r)
            if code_col is not None and r[code_col] in fill:
                ws.cell(ws.max_row, code_col + 1).fill = PatternFill("solid", fgColor=fill[r[code_col]])
        for i, w in enumerate(widths):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
            if w >= 30:
                for cell in ws.iter_cols(min_col=i + 1, max_col=i + 1, min_row=2):
                    for c in cell:
                        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    order = sorted(videos, key=lambda v: (videos[v]["period"], videos[v]["party"], videos[v]["date"], v))
    vrows = []
    for v in order:
        r, m = videos[v], meta.get(v, {})
        vrows.append([r["period"], r["party"], r["actor_name"], r["actor_type"], r["date"], m.get("title", ""),
                      m.get("views", ""), r["status"], int(r["has_P"] or 0), int(r["has_N"] or 0), int(r["has_D"] or 0),
                      int(r["unclassified"] or 0), int(r["n_units"] or 0), int(r["n_P"] or 0), int(r["n_N"] or 0),
                      int(r["n_D"] or 0), int(r["n_review"] or 0), int(r["ocr_available"] or 0), v, link(v)])
    sheet(wb.active, ["구간", "정당", "채널", "채널 유형", "날짜", "제목", "조회수", "상태", "P", "N", "D", "미분류",
                      "단위 수", "P 단위", "N 단위", "D 단위", "review 단위", "OCR 있음", "id", "링크"],
          vrows, [5, 12, 12, 9, 11, 45, 10, 7, 4, 4, 4, 6, 7, 6, 6, 6, 8, 7, 14, 34])
    wb.active.title = "영상"

    urows = []
    for v in order:
        r, m = videos[v], meta.get(v, {})
        for u in units.get(v, []):
            urows.append([r["period"], r["party"], r["actor_name"], r["date"], m.get("title", ""), m.get("views", ""),
                          int(u.get("unit_index") or 0), u["code"], u["quote"], u.get("target", ""), u.get("reason", ""),
                          int(u.get("review") or 0), u.get("sources", ""), int(u.get("ocr_only") or 0), v, link(v)])
    sheet(wb.create_sheet("의미단위"),
          ["구간", "정당", "채널", "날짜", "제목", "조회수", "단위 번호", "코드", "표현", "대상", "이유", "review",
           "출처", "OCR에서만", "id", "링크"],
          urows, [5, 12, 12, 11, 35, 10, 6, 6, 50, 14, 45, 7, 10, 8, 14, 34], code_col=7)

    agg = defaultdict(Counter)
    for v, r in videos.items():
        if r["status"] != "ok":
            continue
        a = agg[(r["period"], r["party"])]
        a["n"] += 1
        for c in "PND":
            a[f"has_{c}"] += int(r[f"has_{c}"] or 0)
        a["unc"] += int(r["unclassified"] or 0)
        for u in units.get(v, []):
            a[f"u_{u['code']}"] += 1
    prow = []
    for (p, party), a in sorted(agg.items(), key=lambda x: (x[0][0], PARTIES.index(x[0][1]) if x[0][1] in PARTIES else 9)):
        nu = sum(a[f"u_{c}"] for c in "PND")
        prow.append([p, party, a["n"]] + [round(100 * a[f"has_{c}"] / a["n"], 1) for c in "PND"]
                    + [round(100 * a["unc"] / a["n"], 1), nu]
                    + [round(100 * a[f"u_{c}"] / nu, 1) if nu else "" for c in "PND"])
    sheet(wb.create_sheet("정당별"),
          ["구간", "정당", "영상", "P 포함률%", "N 포함률%", "D 포함률%(탐색)", "미분류%", "단위 수", "P 구성비%", "N 구성비%", "D 구성비%"],
          prow, [5, 12, 7, 10, 10, 13, 8, 8, 10, 10, 10])
    wb.save(out)
    print(f"저장: {out}")
    print(f"영상 {len(vrows)}행, 의미 단위 {len(urows)}행, 구간×정당 {len(prow)}행")


# ---------- 터미널 보기 ----------
def wrap(s, width=90, indent="      "):
    return textwrap.fill(s or "", width=width, initial_indent=indent, subsequent_indent=indent)


def show_video(vid, videos, meta, units):
    r, m = videos[vid], meta.get(vid, {})
    print(f"\n[{r['period']}구간 · {r['party']} · {r['actor_name']} · {r['date']} · 조회수 {m.get('views', '?'):,}]")
    print(wrap(m.get("title", ""), indent="  제목: ", width=100))
    print(f"  P {r['has_P']} / N {r['has_N']} / D {r['has_D']}  (단위 {r['n_units']}개)  {link(vid)}")
    for u in units.get(vid, []):
        flag = " [review]" if str(u.get("review")) == "1" else ""
        print(f"   {u.get('unit_index')}. {u['code']} ({CODE_KO.get(u['code'], '')}){flag} 대상: {u.get('target', '')}")
        print(wrap("“" + u["quote"] + "”"))
        print(wrap("이유: " + u.get("reason", "")))


def show(args, videos, meta, units):
    if args.id:
        if args.id not in videos:
            sys.exit(f"영상 {args.id}는 선거 구간 3,520개에 없음")
        show_video(args.id, videos, meta, units)
        return
    pool = []
    for v, us in units.items():
        r = videos.get(v)
        if not r or (args.party and r["party"] != args.party) or (args.period and r["period"] != args.period):
            continue
        for u in us:
            if (args.code and u["code"] != args.code) or (args.review and str(u.get("review")) != "1"):
                continue
            pool.append((v, u))
    cond = ", ".join(f"{k}={getattr(args, k)}" for k in ("party", "period", "code") if getattr(args, k))
    print(f"조건 [{cond or '전체'}{', review만' if args.review else ''}]에 맞는 단위 {len(pool)}개 "
          f"(영상 {len({v for v, _ in pool})}개)")
    if args.sort == "views":
        pool.sort(key=lambda x: -meta.get(x[0], {}).get("views", 0))
    else:
        random.Random(args.seed).shuffle(pool)
    shown = set()
    for v, u in pool:
        if v in shown:
            continue
        shown.add(v)
        r, m = videos[v], meta.get(v, {})
        print(f"\n[{r['period']}구간 · {r['party']} · {r['actor_name']} · 조회수 {m.get('views', 0):,}] {link(v)}")
        print(wrap(m.get("title", ""), indent="  제목: ", width=100))
        flag = " [review]" if str(u.get("review")) == "1" else ""
        print(f"  {u['code']} ({CODE_KO.get(u['code'], '')}){flag} 대상: {u.get('target', '')}")
        print(wrap("“" + u["quote"] + "”"))
        print(wrap("이유: " + u.get("reason", "")))
        if len(shown) >= args.show:
            break
    print(f"\n(한 영상의 모든 단위: --id <영상ID>, 다른 사례: --seed 숫자 바꾸기)")


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--show", type=int, help="터미널에 사례 N개 보여 주기 (없으면 엑셀로 내보냄)")
    ap.add_argument("--id", help="한 영상의 모든 단위 보기")
    ap.add_argument("--party", choices=PARTIES)
    ap.add_argument("--period", choices=list("12345"))
    ap.add_argument("--code", choices=list("PND"))
    ap.add_argument("--review", action="store_true", help="LLM이 review 1로 표시한 단위만")
    ap.add_argument("--sort", choices=["random", "views"], default="random")
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", default=str(LLM_DIR / "llm_period_browse.xlsx"))
    args = ap.parse_args()
    videos, meta, units = load()
    if args.show or args.id:
        args.show = args.show or 1
        show(args, videos, meta, units)
    else:
        export_xlsx(videos, meta, units, args.out)


if __name__ == "__main__":
    main()
