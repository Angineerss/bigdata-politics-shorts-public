"""공개 저장소용 스냅샷 만들기와 검사 (커밋 기록 없이 커밋 1개로 올릴 파일)

비공개 저장소의 추적 파일(git ls-files)을 OUT 폴더로 복사하면서 다음을 처리한다.
저장소 안의 파일은 바꾸지 않는다.

  1. 계정 정보 가리기 (모든 판)
     - output/llm/*.json, *.jsonl 의 "orgId"·"email_masked"·"email_sha256" 값 → "***"
       (isolation_check_*_redacted.json 이 이메일·org id를 가린 방식과 같음. 이번에는 sha도 가림)
     - 그 밖의 문서·표에 남은 계정 이메일 해시(앞 8자·16자) → "계정A"·"계정B"
       (README/LLM_실행환경.md, data/llm_blocks/block_log.csv, output/llm/period_all_check.md,
        output/llm/llm_videos_period_all.csv 의 account 열. '계정 2개가 나눠 실행' 기록은 남김)
  2. 논문/ 의 PDF 는 넣지 않음 (논문/참고문헌.md 만 넣음)
  3. 판(variant)
     - B : 원문 포함. 1·2만 적용
     - A : 원문 제외. 자막·OCR·제목·설명 원문 파일(전사 로그·LLM 입력 render_*.jsonl 포함)을 빼고,
           data/shorts_all.csv 는 title·description·tags 열을 지움
     - A2: A + 인용 조각 제외 (A′, 팀 선택 2026-12-12)
           CSV·xlsx 의 quote·quote_*·context·표현 열을 지움, raw_*.jsonl 의 raw_text 와 units[].quote 를 지움,
           인용으로 이루어진 불일치 문서(pilot_r1_disagreements.md, test80_disagreements.md)를 뺌.
           제목 목록(LDA 대표 영상 등)과 LLM·코더의 판단 이유(reason·memo)는 남김
  4. 검사: OUT 안의 모든 파일(xlsx·docx는 압축을 풀고, rds는 gzip을 풀어서)에서
     org id·가린 이메일·이메일 해시(앞 8자 포함)·"orgId" 등 키에 *** 아닌 값·이메일 주소를 찾는다.
     --quotes: 자막·OCR 인용(15자 이상, 저장소의 LLM·코더 의미 단위에서 모음)이 남았는지,
               인용 열 이름이 남았는지도 찾는다 (A2 를 만들 때는 자동).

  테스트 80 블라인드 파일(_AI입력금지 등, .claude/settings.json 읽기 금지 대상)은 Claude가 열지 않는다.
  - verify: 기본은 검사에서 빼고 목록만 보고. --include-blind 는 사용자 터미널에서만.
  - build A2: 블라인드 파일도 인용 열을 지워야 하므로, --include-blind 가 없으면 블라인드 파일을 '보류'로 빼고 만든다.
    공개할 최종본은 사용자 터미널에서 --include-blind 로 만든다.

사용법 (저장소 루트에서, 작업 트리가 깨끗해야 함)
  python -I scripts/make_public_release.py build --variant A2 --out ../public_A2 --include-blind   # 최종본 (사용자 터미널)
  python -I scripts/make_public_release.py verify --out ../public_A2 --include-blind --quotes
  python -I scripts/make_public_release.py build --variant A2 --out ../public_A2                   # 블라인드 보류판 (Claude)
  --manifest PATH 를 주면 파일별 처리 내역(TSV)을 저장한다. A2 는 openpyxl 이 필요하다.

OUT 폴더는 비어 있거나 없어야 한다 (기존 파일을 덮어쓰지 않음).
"""
import argparse
import csv
import gzip
import io
import json
import re
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ACCOUNT_KEYS = ("orgId", "email_masked", "email_sha256")
KEY_RE = re.compile(r'("(?:%s)"\s*:\s*)"[^"]*"' % "|".join(ACCOUNT_KEYS))

# 테스트 80 블라인드: 이름에 _AI입력금지 + .claude/settings.json 읽기 금지 대상
BLIND_RE = re.compile(r"AI입력금지|^data/coding/test80/|^output/test80/test80_(adjudication|disagreements|unit_compare|video_compare)")

# 공개하지 않는 파일 (모든 판): 논문 PDF (출판사 저작권)
EXCLUDE_ALWAYS = [(re.compile(r"^논문/.*\.pdf$"), "논문 PDF (출판사 저작권, 참고문헌.md 로 대신)")]

# A·A2 에서 빼는 원문 파일: 자막·OCR·제목·설명 원문이 행마다 들어 있는 것
EXCLUDE_A = [
    (re.compile(r"^data/analysis_corpus\.csv$"), "제목·설명·자막·OCR 원문 (분석용 코퍼스)"),
    (re.compile(r"^data/transcripts/.*\.csv$"), "자막 원문"),
    (re.compile(r"^data/transcripts/transcribe_log\.txt$"), "자막 원문 (영상마다 자막 앞부분을 찍은 전사 로그)"),
    (re.compile(r"^data/ocr/.*\.csv$"), "OCR 원문"),
    (re.compile(r"^data/repetition_flags\.csv$"), "자막 원문(text 열)"),
    (re.compile(r"^data/special_cases\.csv$"), "제목·설명·자막 원문"),
    (re.compile(r"^data/assign/.*\.csv$"), "제목·설명·태그 원문 (받아쓰기 분담표)"),
    (re.compile(r"^data/collection/01_inventory/UC.*\.csv$"), "채널별 수집 목록 원본 (제목·설명)"),
    (re.compile(r"^data/coding/"), "코더 시트 (영상별 제목·자막·OCR 원문)"),
    (re.compile(r"^share/pilot_round1_30\.csv$"), "제목·자막·OCR 원문"),
    (re.compile(r"^output/flow3/precision/flow3_precision_sheet\.xlsx$"), "판정 시트 (제목·자막·OCR 원문)"),
    (re.compile(r"^output/llm/render_.*\.jsonl$"), "LLM에 넣은 입력 전체 (제목·자막·OCR 원문)"),
]
# A2 에서 더 빼는 파일: 인용으로 이루어진 문서
EXCLUDE_A2 = [
    (re.compile(r"^output/pilot_r1/pilot_r1_disagreements\.md$"), "두 코더 불일치 문서 (의미 단위 인용 115개)"),
    (re.compile(r"^output/test80/test80_disagreements\.md$"), "두 코더 불일치 문서 (pilot_r1 판과 같은 형식, 블라인드라 내용은 안 봄)"),
]
# A·A2 에서 열만 지우는 파일
STRIP_COLS_A = {"data/shorts_all.csv": ["title", "description", "tags"]}
# A2 에서 지우는 인용 열.
# '원석 표현'·'아원 표현'·'합의 표현'·'LLM 의미 단위'·'메모'는 블라인드 파일(test80 조정 시트·오류 분석)의 열 이름이다.
# Claude 는 이 파일을 열지 않았고, 원석 PC 의 verify --include-blind --quotes 결과(파일·열 이름만)로 정했다 (2026-12-12).
# 블라인드가 아닌 파일에는 이 이름의 열이 없다.
QUOTE_COL_RE = re.compile(r"^(quote(_.+)?|context|표현|.+ 표현|LLM 의미 단위|메모)$")

# '부분 원문' 표시용 열 이름 (manifest 의 note)
PARTIAL_COLS = {"title", "quote", "context", "text", "ocr_text", "제목", "표현", "quote_wonseok", "quote_awon",
                "quote_coder", "quote_llm", "word"}

# 인용 검사에서 '남아도 되는' 곳: 코드북·프롬프트의 판정 예시, LLM 판단 이유·코더 메모 열 (A2 에서 남기기로 함)
QUOTE_ALLOWED_RE = re.compile(r"^(코드북/|prompts/|output/llm/system_prompt_rendered\.txt$)")
REASON_COL_RE = re.compile(r"^(reason|memo)(_.+)?$|^이유$")
QUOTE_MIN = 15

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
MASKED_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]{1,4}\*{3}@[A-Za-z0-9.-]+")
UNMASKED_KEY_RE = re.compile(r'"(?:%s)"\s*:\s*"(?!\*\*\*")[^"]+"' % "|".join(ACCOUNT_KEYS))
# 영상 설명에 정당이 스스로 공개한 연락처
PUBLIC_PARTY_EMAILS = {"2024theminjoo@gmail.com", "theminjoo2@gmail.com", "prjustice21@gmail.com"}


def git_files():
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z"], capture_output=True, check=True).stdout
    return [p for p in out.decode("utf-8").split("\0") if p]


def require_clean():
    st = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--untracked-files=no"],
                        capture_output=True, text=True, check=True).stdout
    if st.strip():
        sys.exit("작업 트리에 커밋하지 않은 변경이 있다. 커밋하거나 되돌린 뒤 다시 실행:\n" + st)


def account_values(files):
    """raw 로그·격리 점검 JSON에서 계정 값을 모은다. 해시는 처음 나온 순서로 계정A, 계정B ..."""
    org, masked, shas = set(), set(), []
    for rel in sorted(f for f in files if re.match(r"output/llm/.*\.jsonl?$", f)):
        txt = (ROOT / rel).read_text(encoding="utf-8")
        for k, v in re.findall(r'"(%s)"\s*:\s*"([^"]*)"' % "|".join(ACCOUNT_KEYS), txt):
            if not v or v == "***":
                continue
            if k == "orgId":
                org.add(v)
            elif k == "email_masked":
                masked.add(v)
            elif v not in shas:
                shas.append(v)
    alias = {}
    for i, s in enumerate(shas):
        name = "계정" + chr(ord("A") + i)
        alias[s] = name          # 16자
        alias[s[:8]] = name      # 앞 8자 (merge_llm_period.py 가 쓰는 길이)
    return org, masked, alias


def quote_values():
    """자막·OCR 인용 조각 (15자 이상). LLM 단위는 제목 출처를 빼고(제목 목록은 남기므로), 코더 단위는 모두."""
    qs = set()
    for rel in ["output/llm/llm_units_period_all.csv", "output/llm/llm_units_test80.csv", "output/llm/llm_units_pilot_cli.csv"]:
        with open(ROOT / rel, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                if "title" not in (r.get("sources") or "") and len(r["quote"]) >= QUOTE_MIN:
                    qs.add(r["quote"])
    for rel, cols in [("output/pilot_r1/pilot_r1_unit_compare.csv", ["quote_wonseok", "quote_awon"]),
                      ("output/llm/pilot_cli_vs_coders_units.csv", ["quote_coder", "quote_llm"])]:
        with open(ROOT / rel, encoding="utf-8-sig", newline="") as f:
            for r in csv.DictReader(f):
                for c in cols:
                    if len(r.get(c) or "") >= QUOTE_MIN:
                        qs.add(r[c])
    # 제목 목록은 남기므로 제목과 겹치는 문구, 띄어쓰기 없는 토큰형 문자열은 기준에서 뺌
    with open(ROOT / "data/shorts_all.csv", encoding="utf-8-sig", newline="") as f:
        titles = "\n".join(r["title"] for r in csv.DictReader(f))
    return {q for q in qs if " " in q.strip() and q not in titles}


def xlsx_cells(path):
    """xlsx 셀 값을 (시트!열이름, 이어 붙인 값) 목록으로. openpyxl 이 없으면 None."""
    try:
        import openpyxl
    except ImportError:
        return None
    wb = openpyxl.load_workbook(path, read_only=True)
    fields = []
    for ws in wb.worksheets:
        cols, hdr = {}, None
        for row in ws.iter_rows(values_only=True):
            if hdr is None:
                hdr = [str(c) if c is not None else f"열{i + 1}" for i, c in enumerate(row)]
            for i, c in enumerate(row):
                if c is not None:
                    cols.setdefault(i, []).append(str(c))
        for i, vals in cols.items():
            name = hdr[i] if hdr and i < len(hdr) else f"열{i + 1}"
            fields.append((f"{ws.title}!{name}", "\n".join(vals)))
    return fields


def text_fields(path):
    """인용 검사용: CSV·xlsx 는 열 단위, 그 밖은 파일 전체 (열 이름 None)."""
    if path.suffix == ".csv":
        with open(path, encoding="utf-8-sig", newline="", errors="ignore") as f:
            rows = list(csv.reader(f))
        if rows:
            hdr = rows[0]
            return [(h, "\n".join(r[i] for r in rows[1:] if i < len(r))) for i, h in enumerate(hdr)]
    if path.suffix == ".xlsx":
        cells = xlsx_cells(path)
        if cells is not None:
            return cells
    return [(None, read_text(path))]


def read_text(path):
    b = path.read_bytes()
    if path.suffix in (".xlsx", ".docx"):
        parts = []
        try:
            with zipfile.ZipFile(io.BytesIO(b)) as z:
                parts.append("".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist()))
        except zipfile.BadZipFile:
            parts.append(b.decode("utf-8", "ignore"))
        if path.suffix == ".xlsx":  # XML 문자열만으로는 셀 내용을 놓칠 수 있어 셀 값도 붙임
            cells = xlsx_cells(path)
            if cells is None:
                print(f"  경고: openpyxl 없음, {path.name} 은 XML 문자열로만 검사", file=sys.stderr)
            else:
                parts.extend(v for _, v in cells)
        return "\n".join(parts)
    if path.suffix == ".rds":
        try:
            b = gzip.decompress(b)
        except OSError:
            pass
    return b.decode("utf-8", "ignore")


def is_text(rel):
    return Path(rel).suffix.lower() in {".md", ".csv", ".json", ".jsonl", ".txt", ".r", ".py", ".html", ".tsv", ".sh", ".ps1", ""}


def partial_cols(path):
    """CSV·xlsx 머리줄에서 제목·인용 열을 찾는다."""
    try:
        if path.suffix == ".csv":
            with open(path, encoding="utf-8-sig", newline="") as f:
                hdr = next(csv.reader(f), [])
            return sorted(PARTIAL_COLS & set(hdr))
        if path.suffix == ".xlsx":
            import openpyxl
            wb = openpyxl.load_workbook(path, read_only=True)
            found = set()
            for ws in wb.worksheets:
                for row in ws.iter_rows(max_row=1, values_only=True):
                    found |= PARTIAL_COLS & {str(c) for c in row if c}
            return sorted(found)
        if path.name.startswith("raw_") and path.suffix == ".jsonl":
            return ["quote(raw_text·parsed)"]
    except Exception:
        return []
    return []


# ---- A2: 인용 열 지우기 ----

def strip_csv_text(txt, drop_re=None, drop_names=()):
    """CSV 문자열에서 열을 지운다. BOM·줄바꿈·따옴표 방식(전부 / 필요할 때만)은 원본을 따른다."""
    bom = txt.startswith("﻿")
    body = txt[1:] if bom else txt
    nl = "\r\n" if "\r\n" in body[:body.find("\n") + 1 or len(body)] else "\n"
    quote_all = body.startswith('"')
    rows = list(csv.reader(io.StringIO(body, newline="")))
    if not rows:
        return txt, []
    hdr = rows[0]
    keep = [i for i, c in enumerate(hdr) if not ((drop_re and drop_re.match(c)) or c in drop_names)]
    dropped = [c for i, c in enumerate(hdr) if i not in keep]
    if not dropped:
        return txt, []
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator=nl, quoting=csv.QUOTE_ALL if quote_all else csv.QUOTE_MINIMAL)
    for r in rows:
        w.writerow([r[i] for i in keep if i < len(r)])
    return ("﻿" if bom else "") + buf.getvalue(), dropped


def strip_raw_jsonl(txt):
    out, n = [], 0
    for line in txt.splitlines(keepends=True):
        if not line.strip():
            out.append(line)
            continue
        r = json.loads(line)
        if r.pop("raw_text", None) is not None:
            n += 1
        for u in ((r.get("parsed") or {}).get("units") or []):
            if u.pop("quote", None) is not None:
                n += 1
        out.append(json.dumps(r, ensure_ascii=False) + ("\n" if line.endswith("\n") else ""))
    return "".join(out), n


def strip_xlsx(src, dst):
    """xlsx 각 시트 첫 줄에서 인용 열을 찾아 지운다. 지운 열 이름 목록을 돌려준다."""
    import openpyxl
    wb = openpyxl.load_workbook(src)
    dropped = []
    for ws in wb.worksheets:
        hdr = [c.value for c in ws[1]] if ws.max_row >= 1 else []
        idx = [i + 1 for i, v in enumerate(hdr) if v is not None and QUOTE_COL_RE.match(str(v))]
        for i in reversed(idx):
            dropped.append(f"{ws.title}!{hdr[i - 1]}")
            ws.delete_cols(i)
    if dropped:
        wb.save(dst)
    else:
        shutil.copy2(src, dst)
    return dropped


def build(variant, out, manifest, include_blind):
    require_clean()
    out = Path(out).resolve()
    if out.exists() and any(out.iterdir()):
        sys.exit(f"{out} 가 비어 있지 않다. 빈 폴더나 새 경로를 주시오.")
    if ROOT in out.parents or out == ROOT:
        sys.exit("OUT 은 저장소 밖이어야 한다.")
    a_like, a2 = variant in ("A", "A2"), variant == "A2"
    if a2:
        import openpyxl  # noqa: F401  (없으면 여기서 멈춤)
    files = git_files()
    org, masked, alias = account_values(files)
    alias_re = re.compile("|".join(re.escape(k) for k in sorted(alias, key=len, reverse=True))) if alias else None
    other_re = re.compile("|".join(re.escape(v) for v in sorted(org | masked, key=len, reverse=True))) if (org or masked) else None
    excludes = EXCLUDE_ALWAYS + (EXCLUDE_A if a_like else []) + (EXCLUDE_A2 if a2 else [])

    rows = []
    for rel in files:
        src = ROOT / rel
        blind = bool(BLIND_RE.search(rel))
        hit = next((why for r, why in excludes if r.search(rel)), None)
        if hit:
            rows.append((rel, "제외", hit))
            continue
        if a2 and blind and not include_blind:
            rows.append((rel, "보류(블라인드)", "인용 열을 지워야 해서 사용자 터미널에서 --include-blind 로 만들 것"))
            continue
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        notes = []
        # 내용을 건드리지 않고 복사하는 경우: 블라인드(A·B), 바이너리(xlsx 는 A2 에서 처리), UTF-8 아닌 텍스트
        text_ok = is_text(rel)
        if text_ok:
            try:
                src.read_bytes().decode("utf-8")
            except UnicodeDecodeError:
                text_ok = False
                notes.append("UTF-8 아님, 그대로 복사")
        if blind and not a2:
            shutil.copy2(src, dst)
            rows.append((rel, "포함(블라인드, 검사 안 함)", ""))
            continue
        if not text_ok:
            if a2 and rel.endswith(".xlsx"):
                dropped = strip_xlsx(src, dst)
                if dropped:
                    rows.append((rel, "인용 삭제(A2)", "삭제 열: " + ", ".join(dropped)))
                    continue
            else:
                shutil.copy2(src, dst)
            pc = [] if blind else partial_cols(src)
            rows.append((rel, "포함", "; ".join(notes + (["부분 원문 열: " + ", ".join(pc)] if pc else []))))
            continue
        txt = src.read_bytes().decode("utf-8")  # 줄바꿈(CRLF) 그대로 두려고 바이트로 읽음
        new = txt
        status = "포함"
        if re.match(r"output/llm/.*\.jsonl?$", rel):
            new, n = KEY_RE.subn(r'\1"***"', new)
            if n:
                notes.append(f"계정 키 {n}개 → ***")
        if other_re:
            new, n = other_re.subn("***", new)
            if n:
                notes.append(f"org id·가린 이메일 {n}개 → ***")
        if alias_re:
            new, n = alias_re.subn(lambda m: alias[m.group(0)], new)
            if n:
                notes.append(f"계정 해시 {n}개 → 계정A/B")
        if new != txt:
            status = "포함(가림)"
        if a_like and rel in STRIP_COLS_A:
            new, dropped = strip_csv_text(new, drop_names=STRIP_COLS_A[rel])
            notes.append("삭제 열: " + ", ".join(dropped))
            status = "열 삭제(A)"
        if a2:
            if rel.endswith(".csv"):
                new, dropped = strip_csv_text(new, drop_re=QUOTE_COL_RE)
                if dropped:
                    notes.append("인용 열 삭제: " + ", ".join(dropped))
                    status = "인용 삭제(A2)"
            elif re.match(r"output/llm/raw_.*\.jsonl$", rel):
                new, n = strip_raw_jsonl(new)
                if n:
                    notes.append(f"raw_text·units.quote {n}개 삭제")
                    status = "인용 삭제(A2)"
        dst.write_bytes(new.encode("utf-8"))
        shutil.copystat(src, dst)
        if not blind and status == "포함":
            pc = partial_cols(src)
            if pc:
                notes.append("부분 원문 열: " + ", ".join(pc))
        rows.append((rel, status, "; ".join(notes)))

    if manifest:
        mp = Path(manifest)
        mp.parent.mkdir(parents=True, exist_ok=True)
        with open(mp, "w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, delimiter="\t")
            w.writerow(["path", "status", "note"])
            w.writerows(rows)
    print(f"[{variant}] {out}")
    for k, v in sorted(Counter(r[1] for r in rows).items()):
        print(f"  {k}: {v}")
    return verify(out, include_blind=include_blind, quotes=a2, needles=(org, masked, alias))


def quote_hits(t, qs, prefixes):
    """t 안에 남은 인용 조각 수 (앞 QUOTE_MIN 글자로 먼저 거르고 전체 일치 확인)."""
    found = set()
    for i in range(len(t) - QUOTE_MIN + 1):
        key = t[i:i + QUOTE_MIN]
        if key in prefixes:
            for q in prefixes[key]:
                if t.startswith(q, i):
                    found.add(q)
    return len(found)


def verify(out, include_blind, quotes=False, needles=None):
    out = Path(out).resolve()
    if needles is None:
        needles = account_values(git_files())
    org, masked, alias = needles
    lits = {**{v: "org id" for v in org}, **{v: "가린 이메일" for v in masked},
            **{v.split("@")[0]: "가린 이메일 앞부분" for v in masked if "@" in v and len(v.split("@")[0]) > 3},
            **{k: f"이메일 해시 {len(k)}자" for k in alias}}
    qs, prefixes = set(), {}
    if quotes:
        qs = quote_values()
        for q in qs:
            prefixes.setdefault(q[:QUOTE_MIN], []).append(q)
    problems, skipped, emails, n = [], [], {}, 0
    quote_problem, quote_allowed = [], []
    for p in sorted(out.rglob("*")):
        if not p.is_file() or ".git" in p.relative_to(out).parts:
            continue
        rel = p.relative_to(out).as_posix()
        if BLIND_RE.search(rel) and not include_blind:
            skipped.append(rel)
            continue
        n += 1
        t = read_text(p)
        for lit, kind in lits.items():
            c = t.count(lit)
            if c:
                problems.append((rel, kind, c))
        for m in UNMASKED_KEY_RE.findall(t):
            problems.append((rel, "가리지 않은 계정 키", m[:40]))
        for m in MASKED_EMAIL_RE.findall(t):
            problems.append((rel, "가린 이메일 형태", m))
        for e in set(EMAIL_RE.findall(t)):
            emails.setdefault(e.lower(), set()).add(rel)
        if quotes and p.suffix.lower() not in (".png", ".rds", ".pdf"):
            raw_log = p.suffix == ".jsonl" and p.name.startswith("raw_")
            if raw_log and ('"raw_text"' in t or '"quote"' in t):
                quote_problem.append((rel, "인용 키 남음: raw_text/quote"))
            for col, val in text_fields(p):
                cname = (col or "").split("!")[-1]
                if col is not None and QUOTE_COL_RE.match(cname):
                    quote_problem.append((rel, f"인용 열 남음: {col}"))
                c = quote_hits(val, qs, prefixes)
                if not c:
                    continue
                where = f"{rel}" + (f" [{col}]" if col else "")
                if QUOTE_ALLOWED_RE.match(rel):
                    quote_allowed.append((where, f"코드북·프롬프트 판정 예시 {c}개"))
                elif REASON_COL_RE.match(cname) or raw_log:  # raw 로그는 quote·raw_text 를 지웠으므로 남는 건 reason
                    quote_allowed.append((where, f"판단 이유·메모 속 짧은 인용 {c}개"))
                else:
                    quote_problem.append((where, f"인용 조각 {c}개"))
    print(f"검사한 파일 {n}개, 검사에서 뺀 블라인드 파일 {len(skipped)}개")
    for s in skipped:
        print("  (안 봄)", s)
    if problems:
        print(f"계정 정보 문제 {len(problems)}건:")
        for rel, kind, c in problems:
            print(f"  {kind}: {rel} ({c})")
    else:
        print("계정 정보(org id·가린 이메일·이메일 해시 16자/8자·*** 아닌 계정 키): 0건")
    other = {e: fs for e, fs in emails.items() if e not in PUBLIC_PARTY_EMAILS and not e.endswith("noreply.github.com")}
    party = {e: fs for e, fs in emails.items() if e in PUBLIC_PARTY_EMAILS}
    print(f"이메일 주소: 정당 공개 연락처 {len(party)}종({sum(len(v) for v in party.values())}개 파일), 그 밖 {len(other)}종")
    for e, fs in sorted(other.items()):
        print(f"  확인 필요: {e} ← {', '.join(sorted(fs)[:3])}{' 외' if len(fs) > 3 else ''}")
    if quotes:
        print(f"인용 조각 검사 (자막·OCR 인용 {len(qs)}개 기준, {QUOTE_MIN}자 이상):")
        if quote_problem:
            print(f"  문제 {len(quote_problem)}건:")
            for rel, what in quote_problem:
                print(f"    {what}: {rel}")
        else:
            print("  인용 열·인용 조각: 0건")
        for where, what in quote_allowed:
            print(f"  남김(허용) {what}: {where}")
    return 1 if (problems or quote_problem) else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("--variant", choices=["A", "A2", "B"], required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--manifest")
    b.add_argument("--include-blind", action="store_true", help="블라인드 파일도 처리·검사 (사용자 터미널에서만)")
    v = sub.add_parser("verify")
    v.add_argument("--out", required=True)
    v.add_argument("--include-blind", action="store_true", help="블라인드 파일까지 검사 (사용자 터미널에서만)")
    v.add_argument("--quotes", action="store_true", help="인용 조각·인용 열이 남았는지도 검사 (A2)")
    a = ap.parse_args()
    if a.cmd == "build":
        sys.exit(build(a.variant, a.out, a.manifest, a.include_blind))
    sys.exit(verify(a.out, a.include_blind, a.quotes))


if __name__ == "__main__":
    main()
