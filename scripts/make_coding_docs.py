"""코더별 메시지 코딩 문서(HTML → 구글 문서) 만들기. 아원 양식(영상마다 원문 → 분류 기록 표 → 메모)을 따른다.

입력 : data/coding_sample_276.csv, data/analysis_corpus.csv
출력 : data/coding/coding_<set>_<coder>.html  (드라이브에 text/html로 올리면 구글 문서로 변환됨)
실행 : python -I scripts/make_coding_docs.py --set pilot

양식에서 바꾼 점 (방법론 3.2절·팀 합의 때문)
  - 유튜브 링크를 넣지 않는다: 사람과 LLM이 같은 텍스트만 본다
  - 원문을 제목 / 음성 자막 / 화면 글자(OCR) 세 출처로 나눠 보여 준다
  - 분류 기록 표에 '대상' 열을 더한다 (Dirty 대상 범위 확인용). 출처는 적지 않는다(2026-12-05):
    해당 표현을 원문 그대로 복사하므로 제목·자막·OCR과 문자열을 맞춰 자동으로 찾는다
  - 메모 칸 아래에 소요 시간·unsure·asr_problem 줄을 둔다
영상 순서는 make_coding_sheets.py와 같은 코더별 seed로 섞는다.
"""
import argparse
import csv
import html
import random
from pathlib import Path

CODERS = {"wonseok": ("원석", 20261205), "awon": ("아원", 20261206)}
PERIOD_LABEL = {"1": "1구간 20대 대선", "2": "2구간 8회 지선", "3": "3구간 22대 총선",
                "4": "4구간 21대 대선", "5": "5구간 9회 지선"}
EMPTY = {"", "NA"}
BLANK_ROWS = 5

TD = 'style="border:1px solid #999;padding:4px;vertical-align:top"'
TH = 'style="border:1px solid #999;padding:4px;background:#dde4ee;font-weight:bold"'
TABLE = 'style="border-collapse:collapse;width:100%"'

GUIDE = """
<h1>메시지 코딩 — 시험 코딩 ({coder}, 영상 {n}개)</h1>
<p>코드북: <b>코드북_v1_초안</b> (같은 폴더). 판정 순서 Q1 게시 주체 자신의 정치적 주장인가 → Q2 누구를 향하나 → Q3 어떻게 말하나.</p>
<table {table}><tr><td {th}>분류</td><td {th}>positive</td><td {th}>negative</td><td {th}>dirty</td><td {th}>판단 보류 (N과 D 사이)</td></tr>
<tr><td {td}><b>표시</b></td><td {td}>+</td><td {td}>-</td><td {td}>/</td><td {td}>?</td></tr></table>
<ol>
<li>영상마다 제목, 음성 자막, 화면 글자(OCR)를 모두 읽는다. 유튜브 영상은 보지 않는다(LLM과 같은 정보만 본다). OCR이 '(추출 안 함)'이면 화면 글자가 없다는 뜻이 아니라 OCR을 돌리지 않은 영상이다.</li>
<li>게시 정당·후보 자신의 정치적 주장을 의미 단위로 나눠 <b>2) 메시지 분류 기록</b> 표에 한 줄씩 적는다. 줄이 모자라면 표에 행을 추가한다.</li>
<li><b>해당 표현</b>: 원문을 그대로 복사한다(고치거나 요약하지 않음, 받아쓰기 오류도 그대로). "내용 다"처럼 줄여 쓰지 않는다.</li>
<li><b>출처 사이 중복</b>: 같은 주장이 자막과 화면 글자, 또는 제목과 발화에 함께 나오면 한 줄로만 적는다(출처는 따로 적지 않는다). 제목이나 화면 글자에만 있는 새 주장은 따로 적는다.</li>
<li><b>대상</b>: + 는 '자기', - 와 / 는 공격 대상(정당·인물·기관 이름).</li>
<li>+ - / 가 하나도 없는 영상은 표를 비워 둔다(Unclassified).</li>
<li><b>3) 메모</b>에 애매한 점을 적고, 영상 하나를 끝낼 때마다 소요 시간(분)을 적는다. 애매하면 unsure에 1, 받아쓰기·OCR 오류로 판단이 어려우면 asr_problem에 1.</li>
<li>다른 코더와 상의하지 않고, 다른 코더 문서와 LLM 결과를 보지 않는다. 표의 열 구성과 영상 머리말(영상 ID 줄)은 고치지 않는다(나중에 프로그램으로 읽음).</li>
</ol>
<hr>
"""


def clean(x):
    return "" if x is None or x.strip() in EMPTY else x.strip()


def esc(s):
    return html.escape(s).replace("\n", "<br>")


def video_block(k, r):
    title = r["title"] or "(제목 없음)"
    speech = r["text"] or "(음성 자막 없음)"
    ocr = r["ocr_text"] or "(추출 안 함)"
    rows = "".join(f"<tr>{''.join(f'<td {TD}>&nbsp;</td>' for _ in range(4))}</tr>" for _ in range(BLANK_ROWS))
    return f"""
<h2>영상 {k:02d}. {esc(title)}</h2>
<p><b>정당</b> {esc(r['party'])} &nbsp;|&nbsp; <b>채널</b> {esc(r['actor_name'])} &nbsp;|&nbsp; <b>게시일</b> {r['date']} &nbsp;|&nbsp; <b>구간</b> {PERIOD_LABEL[r['period']]} &nbsp;|&nbsp; 영상 ID: {r['id']}</p>
<h3>1) 원문</h3>
<p><b>[제목]</b> {esc(title)}</p>
<p><b>[음성 자막]</b> {esc(speech)}</p>
<p><b>[화면 글자(OCR)]</b> {esc(ocr)}</p>
<h3>2) 메시지 분류 기록</h3>
<table {TABLE}><tr><td {TH}>해당 표현</td><td {TH}>잠정 분류</td><td {TH}>대상</td><td {TH}>판단 이유</td></tr>{rows}</table>
<h3>3) 고민되는 부분 / 분류 기준 메모</h3>
<p>&nbsp;</p>
<p>소요 시간(분): &nbsp;&nbsp;&nbsp; | unsure: &nbsp;&nbsp;&nbsp; | asr_problem: </p>
<hr>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=["pilot", "main"], required=True)
    args = ap.parse_args()

    sample = [r for r in csv.DictReader(open("data/coding_sample_276.csv", encoding="utf-8-sig"))
              if r["set"] == args.set]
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
        random.Random(seed).shuffle(rows)            # make_coding_sheets.py와 같은 순서
        rows = [{**m, **corpus[m["id"]]} for m in rows]
        body = GUIDE.format(coder=coder_ko, n=len(rows), table=TABLE, th=TH, td=TD)
        body += "".join(video_block(k, r) for k, r in enumerate(rows, start=1))
        out = Path(f"data/coding/coding_{args.set}_{coder}.html")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(f'<!DOCTYPE html><html><head><meta charset="utf-8"></head><body>{body}</body></html>',
                       encoding="utf-8")
        print(out, len(rows), out.stat().st_size)


if __name__ == "__main__":
    main()
