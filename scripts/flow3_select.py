"""흐름 3(비상계엄 정당 비교) 대상 영상 선정.

실행: python -I scripts/flow3_select.py
입력: data/analysis_corpus.csv, dict/flow3_keywords.csv, output/llm/llm_videos_period_all.csv
출력:
  data/flow3_docs.csv            계엄 영상 목록 (id, date, party, phase, actor, match_kind, matched, llm_done)
  output/flow3/precision/flow3_precision_sample.csv  정밀도 판정용 표본 (정당 채널에서 확장 표현으로만 걸린 영상 20개,
                                     relevant 칸은 사람이 채움. 12-08 표본과 같게 정당 채널에서만 뽑음)

판단 근거 (2026-12-08 결정):
- 기간: 계엄 당일 2024-12-03 ~ 21대 대선 D-1 2025-06-02. 연장(~2025-04-03) + 4구간
- 대상 채널 (2026-12-10 결정, 같은 날 '후보 확정일 기준'안을 바꿈): 정당 공식 채널은 전 기간,
  4구간 후보 채널(이재명·김문수·이준석)은 21대 대선 구간(D-60 ~ D-1, 2025-04-04 ~ 06-02)에서만 소속 정당에 합침.
  첫째·둘째 갈래의 in_sample()과 같은 규칙으로 통일. 근거: 대선에서는 후보가 정당 메시지의 중심이 되므로
  후보 채널을 소속 정당에 합치고(코드북에서 후보 채널의 '자기'는 후보와 소속 정당), 정당 채널과 같은
  선거 구간으로 잘라 기준을 통일. 한계: 대선 구간에 당내 경선 기간이 포함되어 후보 확정 전 영상도 들어감.
  조국혁신당·정의당은 정당 채널만. (dict/flow3_candidate_confirm.csv의 확정일은 선정에 쓰지 않고 한계 서술용)
- 키워드 1번 이상 (고유명사 이슈 규칙과 같음). 해시태그(#단어)는 지우고 셈
- 결과물은 LDA 토픽모델링(R/14). 연장 구간 영상의 LLM 메시지 분류는 하지 않음 (2026-12-08 결정). llm_done 열은 참고용
"""
import csv
import random
import re
import unicodedata

START, SPLIT, END = "2024-12-03", "2025-04-04", "2025-06-02"

kw = list(csv.DictReader(open("dict/flow3_keywords.csv", encoding="utf-8-sig")))
core = re.compile("|".join(f"(?:{k['pattern']})" for k in kw if k["kind"] == "core"))
ext = re.compile("|".join(f"(?:{k['pattern']})" for k in kw if k["kind"] == "ext"))
hashtag = re.compile(r"#\S+")

CANDIDATES = {"더불어민주당": "이재명", "국민의힘": "김문수", "개혁신당": "이준석"}  # 4구간 후보 (in_sample()과 같음)

def in_scope(r, d):
    if r["actor_type"] == "party":
        return True
    return (r["actor_type"] == "candidate" and CANDIDATES.get(r["party"]) == r["actor_name"]
            and d >= SPLIT)  # 대선 구간(D-60 = 2025-04-04)부터

done = {r["id"] for r in csv.DictReader(open("output/llm/llm_videos_period_all.csv", encoding="utf-8-sig"))}

out = []
for r in csv.DictReader(open("data/analysis_corpus.csv", encoding="utf-8-sig")):
    d = r["date"][:10]
    if not (START <= d <= END and in_scope(r, d)):
        continue
    doc = hashtag.sub(" ", unicodedata.normalize("NFC", r["doc"] or ""))
    c, e = core.findall(doc), ext.findall(doc)
    if not (c or e):
        continue
    m = core.search(doc) or ext.search(doc)
    out.append({
        "id": r["id"], "date": d, "party": r["party"],
        "phase": "연장" if d < SPLIT else "4구간",
        "actor": "정당채널" if r["actor_type"] == "party" else "후보채널",
        "match_kind": "core" if c else "ext",
        "matched": m.group(0),
        "context": doc[max(0, m.start() - 40): m.end() + 40].replace("\n", " "),
        "title": r["title"],
        "llm_done": int(r["id"] in done),
    })

cols = ["id", "date", "party", "phase", "actor", "match_kind", "matched", "llm_done"]
with open("data/flow3_docs.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(out)

random.seed(2026)
ext_only = [o for o in out if o["match_kind"] == "ext"]
ext_party = [o for o in ext_only if o["actor"] == "정당채널"]
sample = random.sample(ext_party, min(20, len(ext_party)))
with open("output/flow3/precision/flow3_precision_sample.csv", "w", encoding="utf-8-sig", newline="") as f:
    w = csv.DictWriter(f, ["id", "date", "party", "matched", "title", "context", "relevant", "judge", "memo"],
                       extrasaction="ignore")
    w.writeheader(); w.writerows(sample)

from collections import Counter
cnt = Counter((o["phase"], o["party"], o["actor"]) for o in out)
print(f"계엄 영상 {len(out)}개 (core {len(out)-len(ext_only)} / 확장 표현만 {len(ext_only)})")
for k in sorted(cnt):
    print(" ", k, cnt[k])
print(f"판정 표본 {len(sample)}개 (흐름 3 결과물은 LDA라 연장 구간 LLM 분류는 하지 않음, 12-08 결정)")
