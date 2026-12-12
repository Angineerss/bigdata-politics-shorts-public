"""숏츠 메시지 LLM 분류 (방법론_LLM_메시지분류.md 4.3·4.5·5장)

프롬프트 : prompts/llm_classify_v1.md (시스템 지시 + 사용자 틀) + 코드북/코드북_v1.3.md 전문
모델     : claude-opus-5-5. 온도는 이 모델에서 설정할 수 없어(보내면 400) effort를 고정해 기록한다
출력     : JSON 스키마로 강제한 구조화 출력 (OUTPUT_SCHEMA). has_P/N/D는 LLM에게 묻지 않고 의미 단위로 계산한다

하위 명령
  render : API 없이 요청을 만들어 파일로 저장 (점검용). 예) python -I scripts/llm_classify.py render --set pilot
  run    : API로 분류해 원 응답을 JSONL에 덧붙인다. 중단 뒤 다시 실행하면 끝난 영상은 건너뛴다
           예) python -I scripts/llm_classify.py run --set pilot --tag pilot_v1
  export : JSONL → 의미 단위 CSV + 영상 CSV.    예) python -I scripts/llm_classify.py export --tag pilot_v1

대상(--set)
  pilot  : 시험 1회차 30개 (개발 자료)
  dev    : data/dev_ids.csv 개발용 영상 (평가 표본 밖)
  test   : 테스트 80개 (평가 자료, 한 번만). --allow-test가 있어야 하고 두 코더의 코딩 파일이 모두 있어야 실행된다
  period : --period N 구간의 선거 구간 영상 전체 (in_sample, 구간별 실행)
  ids    : --ids 파일(열 이름 id)의 영상

블라인드
  - 화면에는 진행 개수만 출력하고 분류 내용은 출력하지 않는다. 결과는 파일로만 저장한다
  - test 결과 파일은 정답지 확정 전까지 열지 않는다 (방법론 4.5절)

자동 점검 (방법론 5장)
  ① quote가 sources에 적은 출처 중 하나의 연속 부분 문자열인가 (공백만 정규화)
  ② sources에 ocr이 있는데 OCR 텍스트가 비어 있지 않은가
  ③ code·sources가 허용 값인가  ④ JSON이 읽히는가
  ①~④에 걸리면 1번 다시 요청하고, 그래도 걸리면 status = check_fail (결측)
  ⑤ 같은 영상 안에서 quote 유사도 0.8 이상인 단위 쌍 → dup_flag (검토 목록, 결측 아님)

실행 방식(--backend)
  api : Anthropic API (환경변수 ANTHROPIC_API_KEY. 키는 파일에 적지 않는다). pip install anthropic 필요
  cli : 구독 계정으로 로그인한 Claude Code를 영상마다 `claude -p`로 한 번씩 새로 띄운다 (LLM_실행환경.md)
        - 시스템 프롬프트를 연구 프롬프트로 바꾸고(--system-prompt), 도구·MCP·슬래시 명령을 모두 끈다
        - 출력은 --json-schema로 OUTPUT_SCHEMA를 강제한다. 모델(--model)·effort(--effort) 고정, fallback 없음
        - 사용량 한도에 걸리면 재시도하지 않고 전체 실행을 멈춘다. 한도가 풀린 뒤 같은 명령을 다시 실행하면
          끝난 영상은 건너뛰고 이어서 돈다. 다른 오류가 5번 연달아 나도 멈춘다
        - 기본 동시 실행 1개 (--workers)
        - 묶음 폴더에서만 실행된다. 같은 PC에서 다른 계정을 쓸 때는 --config-dir로 분류 전용 설정 폴더
          (CLAUDE_CONFIG_DIR)를 준다. 기존 ~/.claude의 로그인·메모리·설정·훅과 섞이지 않는다
        - check-isolation: 같은 설정으로 "보이는 지침·메모리·파일·계정 정보·도구를 적어라"를 한 번 물어
          output/llm/isolation_check_*.json에 저장한다 (보고서 부록용)

분류 PC 묶음(bundle, 연구 PC에서만 실행)
  python -I scripts/llm_classify.py bundle --out ../llm_run
  → 프롬프트·코드북·이 스크립트 + data/llm_input.csv(분류 대상 영상 텍스트만) + data/test_ids.csv(테스트 id 목록)
    테스트 80개 텍스트는 넣지 않는다. 두 코더가 테스트 코딩 파일을 제출한 뒤
    bundle --out ../llm_run --include-test 로 data/llm_input_test80.csv를 추가로 만든다(코더 파일이 있어야 실행됨)
  묶음 폴더에서는 data/llm_input.csv가 있으면 그 파일을 코퍼스로 쓴다(묶음 모드).
  묶음 모드에는 코더 파일이 없으므로 테스트 실행은 --allow-test와 --coders-submitted YYYY-MM-DD(두 코더 제출
  확인 날짜)가 있어야 하고, 이 날짜를 결과 기록에 남긴다
"""
import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROMPT_FILE = ROOT / "prompts" / "llm_classify_v1.md"
# 연구 저장소에서는 코드북/ 폴더, bundle로 만든 묶음 폴더에서는 맨 위(833행에서 그 자리로 복사)
CODEBOOK_FILE = next((p for p in (ROOT / "코드북" / "코드북_v1.3.md", ROOT / "코드북_v1.3.md") if p.exists()),
                     ROOT / "코드북" / "코드북_v1.3.md")
CORPUS = ROOT / "data" / "analysis_corpus.csv"
SAMPLE = ROOT / "data" / "coding_sample_276.csv"
DEV_IDS = ROOT / "data" / "dev_ids.csv"
PERIODS = ROOT / "data" / "periods.csv"
OUT_DIR = ROOT / "output" / "llm"
TEST_CODER_FILES = [ROOT / "data" / "coding" / "test80" / f"coding_test80_{c}_AI입력금지.xlsx" for c in ("wonseok", "awon")]
BUNDLE_INPUT = ROOT / "data" / "llm_input.csv"            # 묶음 모드 코퍼스 (테스트 제외)
BUNDLE_TEST = ROOT / "data" / "llm_input_test80.csv"      # 두 코더 제출 뒤에만 생김
BUNDLE_TEST_IDS = ROOT / "data" / "test_ids.csv"
BUNDLE_MODE = BUNDLE_INPUT.exists()
BUNDLE_FIELDS = ["id", "party", "actor_name", "actor_type", "date", "period", "period_label", "in_sample", "eval",
                 "title", "text", "ocr_text"]
CLI_LOGIN_RE = re.compile(r"not logged in|please run /login|invalid api key|authentication", re.I)
CLI_LIMIT_RE = re.compile(r"usage limit|limit reached|hit your limit|rate.?limit|too many requests|quota", re.I)

MODEL = "claude-opus-5-5"
MAX_TOKENS = 16000
SOURCE_FIELD = {"title": "title", "speech": "text", "ocr": "ocr_text"}
CANDIDATES = {"1": {"이재명", "윤석열", "심상정"}, "4": {"이재명", "김문수", "이준석"}}

OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "units": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "quote": {"type": "string"},
                    "sources": {"type": "array", "items": {"type": "string", "enum": ["title", "speech", "ocr"]}},
                    "target": {"type": "string"},
                    "reason": {"type": "string"},
                    "code": {"type": "string", "enum": ["P", "N", "D"]},
                    "review": {"type": "integer", "enum": [0, 1]},
                },
                "required": ["quote", "sources", "target", "reason", "code", "review"],
                "additionalProperties": False,
            },
        },
        "unsure": {"type": "integer", "enum": [0, 1]},
        "asr_problem": {"type": "integer", "enum": [0, 1]},
    },
    "required": ["units", "unsure", "asr_problem"],
    "additionalProperties": False,
}


# ---------- 프롬프트 ----------
def load_prompt():
    raw = PROMPT_FILE.read_text(encoding="utf-8")
    m = re.search(r"<<<SYSTEM>>>\n(.*?)\n<<<USER>>>\n(.*?)\n<<<END>>>", raw, re.S)
    if not m:
        sys.exit(f"{PROMPT_FILE}에서 <<<SYSTEM>>> / <<<USER>>> / <<<END>>> 표시를 찾지 못함")
    system_tpl, user_tpl = m.group(1), m.group(2)
    codebook = CODEBOOK_FILE.read_text(encoding="utf-8").strip()
    system = system_tpl.replace("{{CODEBOOK}}", codebook)
    schema_txt = json.dumps(OUTPUT_SCHEMA, ensure_ascii=False, sort_keys=True)
    sha = hashlib.sha256("\n\0\n".join([system, user_tpl, schema_txt]).encode("utf-8")).hexdigest()
    return system, user_tpl, sha, hashlib.sha256(codebook.encode("utf-8")).hexdigest()


# ---------- 데이터 ----------
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def load_corpus():
    if BUNDLE_MODE:
        rows = {}
        for path in (BUNDLE_INPUT, BUNDLE_TEST):
            if path.exists():
                for r in read_csv(path):
                    r["in_sample"] = r["in_sample"] == "1"
                    rows[r["id"]] = r
        return rows
    periods = read_csv(PERIODS)
    labels = {p["period"]: f'{p["period"]}구간 {p["label"]}' for p in periods}
    evals = {r["id"].strip(): "dev" for r in read_csv(DEV_IDS)}
    evals.update({r["id"].strip(): r["eval"] for r in read_csv(SAMPLE)})
    rows = {}
    for r in read_csv(CORPUS):
        period = next((p["period"] for p in periods if p["start"] <= r["date"] <= p["end"]), "")
        r["period"] = period
        r["period_label"] = labels.get(period, "구간 밖")
        r["in_sample"] = bool(period) and (r["actor_type"] == "party" or r["actor_name"] in CANDIDATES.get(period, set()))
        r["eval"] = evals.get(r["id"], "")
        rows[r["id"]] = r
    return rows


def load_test_ids():
    if BUNDLE_MODE:
        return {r["id"].strip() for r in read_csv(BUNDLE_TEST_IDS)}
    return {r["id"].strip() for r in read_csv(SAMPLE) if r["eval"] == "test"}


def select_ids(args, corpus):
    if args.set == "test" and BUNDLE_MODE and not BUNDLE_TEST.exists():
        sys.exit(f"{BUNDLE_TEST.relative_to(ROOT)}가 없음. 두 코더 제출 뒤 연구 PC에서 bundle --include-test로 만든다")
    if args.set in ("pilot", "test") and not BUNDLE_MODE:
        ids = [r["id"] for r in read_csv(SAMPLE) if r["eval"] == args.set]
    elif args.set == "dev" and not BUNDLE_MODE:
        ids = [r["id"] for r in read_csv(DEV_IDS)]
    elif args.set in ("pilot", "test", "dev"):
        ids = [i for i, r in corpus.items() if r["eval"] == args.set]
    elif args.set == "period":
        if not args.period:
            sys.exit("--set period에는 --period N이 필요함")
        ids = [i for i, r in corpus.items() if r["in_sample"] and r["period"] == str(args.period)]
    else:
        if not args.ids:
            sys.exit("--set ids에는 --ids 파일이 필요함")
        ids = [r["id"] for r in read_csv(args.ids)]
    ids = [i.strip() for i in ids]
    missing = [i for i in ids if i not in corpus]
    if missing:
        print(f"코퍼스에 없는 영상 {len(missing)}개는 건너뜀: {missing[:5]}")
    ids = [i for i in ids if i in corpus]
    test_ids = load_test_ids()
    overlap = [i for i in ids if i in test_ids]
    if overlap and (args.set in ("pilot", "dev") or (args.set == "ids" and not args.allow_test)):
        sys.exit(f"테스트 영상 {len(overlap)}개가 들어 있음. 테스트 영상은 개발에 쓰지 않는다 "
                 "(평가가 끝난 뒤 대기열 묶음을 돌릴 때는 --set ids --allow-test)")
    if overlap and args.set == "period" and not args.allow_test:
        sys.exit(f"이 구간에 테스트 영상 {len(overlap)}개가 들어 있음. 구간 전체 분류는 테스트 평가가 끝난 뒤 "
                 "--allow-test를 붙여 실행한다")
    if args.limit:
        ids = ids[: args.limit]
    return ids


def render_user(user_tpl, r):
    return user_tpl.format(
        party=r["party"], actor_name=r["actor_name"], date=r["date"], period_label=r["period_label"],
        title=r["title"], speech=r["text"] or "(음성 자막 없음)", ocr=r["ocr_text"] or "(추출 안 함)")


# ---------- 점검 ----------
def norm_ws(s):
    # NFC: 코퍼스 제목 일부가 자모 분리형(NFD)이라 LLM이 완성형으로 옮긴 인용이 ①에 걸렸다 (2026-12-08 수정)
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", s or "")).strip()


def check_output(parsed, r):
    """①~④ 문제 목록과 ⑤ 중복 쌍 수를 돌려준다"""
    problems = []
    units = parsed.get("units")
    if not isinstance(units, list):
        return ["④ units 없음"], 0
    for k, u in enumerate(units, 1):
        if u.get("code") not in ("P", "N", "D"):
            problems.append(f"③ {k}번 code={u.get('code')!r}")
        srcs = u.get("sources") or []
        if not srcs or any(s not in SOURCE_FIELD for s in srcs):
            problems.append(f"③ {k}번 sources={srcs!r}")
            continue
        if "ocr" in srcs and not (r["ocr_text"] or "").strip():
            problems.append(f"② {k}번 OCR 없는 영상에 ocr 출처")
        q = norm_ws(u.get("quote"))
        if not q or not any(q in norm_ws(r[SOURCE_FIELD[s]]) for s in srcs if s in SOURCE_FIELD):
            problems.append(f"① {k}번 quote가 출처 원문에 없음")
    quotes = [norm_ws(u.get("quote")) for u in units]
    dup = sum(1 for a in range(len(quotes)) for b in range(a + 1, len(quotes))
              if quotes[a] and quotes[b] and SequenceMatcher(None, quotes[a], quotes[b]).ratio() >= 0.8)
    return problems, dup


# ---------- render ----------
def cmd_render(args):
    system, user_tpl, sha, cb_sha = load_prompt()
    corpus = load_corpus()
    ids = select_ids(args, corpus)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"render_{args.set}{args.period or ''}.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for i in ids:
            f.write(json.dumps({"id": i, "user": render_user(user_tpl, corpus[i])}, ensure_ascii=False) + "\n")
    (OUT_DIR / "system_prompt_rendered.txt").write_text(system, encoding="utf-8")
    print(f"영상 {len(ids)}개 → {out.relative_to(ROOT)}")
    print(f"시스템 프롬프트 {len(system):,}자 → output/llm/system_prompt_rendered.txt")
    print(f"prompt_sha {sha}\ncodebook_sha {cb_sha}")


# ---------- run ----------
def done_ids(path):
    out = set()
    if path.exists():
        for line in open(path, encoding="utf-8"):
            try:
                rec = json.loads(line)
            except json.JSONDecodeError:
                continue
            if rec.get("status") in ("ok", "check_fail", "refusal"):
                out.add(rec["id"])
    return out


def call_once(client, system, user, effort):
    import anthropic
    started = datetime.now(timezone.utc).isoformat()
    rec = {"started_at": started}
    try:
        resp = client.messages.create(
            model=MODEL,
            max_tokens=MAX_TOKENS,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral", "ttl": "1h"}}],
            messages=[{"role": "user", "content": user}],
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
    except anthropic.BadRequestError as e:
        return {**rec, "status": "error", "error": f"400 {e.message}"}
    except anthropic.RateLimitError as e:
        return {**rec, "status": "error", "error": f"429 {e.message}"}
    except anthropic.APIStatusError as e:
        return {**rec, "status": "error", "error": f"{e.status_code} {e.message}"}
    except anthropic.APIConnectionError as e:
        return {**rec, "status": "error", "error": f"connection {e}"}
    rec.update({
        "finished_at": datetime.now(timezone.utc).isoformat(),
        "model": resp.model, "request_id": resp._request_id, "stop_reason": resp.stop_reason,
        "usage": resp.usage.to_dict(),
    })
    if resp.stop_reason == "refusal":
        cat = resp.stop_details.category if resp.stop_details else None
        return {**rec, "status": "refusal", "error": f"refusal category={cat}"}
    text = next((b.text for b in resp.content if b.type == "text"), "")
    rec["raw_text"] = text
    if resp.stop_reason == "max_tokens":
        return {**rec, "status": "error", "error": "max_tokens"}
    try:
        rec["parsed"] = json.loads(text)
    except json.JSONDecodeError:
        return {**rec, "status": "retry", "problems": ["④ JSON 읽기 실패"]}
    rec["status"] = "parsed"
    return rec


def cli_setup(args):
    """cli 방식 공통 점검. claude 실행 파일 경로와 하위 프로세스 환경을 돌려준다"""
    if not BUNDLE_MODE:
        sys.exit("cli 방식은 묶음 폴더(bundle로 만든 저장소 밖 폴더)에서만 실행한다. 연구 저장소에서는 "
                 "CLAUDE.md가 자동으로 읽힐 수 있다")
    claude_exe = shutil.which("claude")
    if not claude_exe:
        sys.exit("claude 명령을 찾지 못함. Claude Code를 설치하고 구독 계정으로 로그인한다")
    if claude_exe.lower().endswith((".cmd", ".bat")):
        sys.exit(f"{claude_exe}는 배치 파일이라 여러 줄 시스템 프롬프트가 깨진다. 공식 설치 프로그램(claude.exe)으로 설치한다")
    # API 키 등이 있으면 구독 로그인 대신 그 키(다른 계정)로 과금된다. Claude 관련 환경변수는 비운다
    keep = {"CLAUDE_CODE_GIT_BASH_PATH"}
    env = {k: v for k, v in os.environ.items()
           if k in keep or not (k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "CLAUDE_CONFIG_DIR")) or k == "CLAUDECODE")}
    args.env_removed = sorted(k for k in os.environ if k not in env)
    if args.config_dir:
        cfg = args.config_dir.resolve()
        if cfg == (Path.home() / ".claude").resolve():
            sys.exit("--config-dir에 기본 설정 폴더(~/.claude)를 줄 수 없다. 분류 전용 빈 폴더를 쓴다")
        if not cfg.is_dir():
            sys.exit(f"{cfg}가 없음. 먼저 $env:CLAUDE_CONFIG_DIR=\"{cfg}\" 로 claude를 실행해 분류용 계정으로 로그인한다")
        env["CLAUDE_CONFIG_DIR"] = str(cfg)
        args.config_dir = cfg
    elif os.environ.get("CLAUDE_CONFIG_DIR"):
        args.config_dir = Path(os.environ["CLAUDE_CONFIG_DIR"]).resolve()
        env["CLAUDE_CONFIG_DIR"] = str(args.config_dir)
    args.account = cli_account(claude_exe, env)
    a = args.account
    print(f"계정 {a['email_masked']} ({a['subscriptionType']}, {a['authMethod']}), 설정 폴더 {a['configDirectory']}")
    if args.env_removed:
        print(f"하위 프로세스에서 비운 환경변수: {', '.join(args.env_removed)}")
    return claude_exe, env


def cli_account(claude_exe, env):
    """claude auth status로 로그인 계정을 확인한다. 이메일은 가려서 기록하고 해시를 남긴다"""
    p = subprocess.run([claude_exe, "auth", "status", "--json"], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=60, cwd=ROOT, env=env)
    try:
        st = json.loads(p.stdout)
    except json.JSONDecodeError:
        sys.exit(f"claude auth status를 읽지 못함: {(p.stderr or p.stdout)[-300:]}")
    if not st.get("loggedIn"):
        sys.exit("로그인되어 있지 않음. 이 설정 폴더로 claude를 실행해 분류용 구독 계정으로 로그인한다")
    if "api" in str(st.get("authMethod", "")).lower() or not st.get("subscriptionType"):
        sys.exit(f"구독 로그인이 아님 (authMethod={st.get('authMethod')}). API 키 과금을 막기 위해 멈춘다")
    email = st.get("email") or ""
    user, _, dom = email.partition("@")
    return {"email_masked": f"{user[:2]}***@{dom}" if email else "", "email_sha256": hashlib.sha256(email.lower().encode()).hexdigest()[:16],
            "authMethod": st.get("authMethod", ""), "subscriptionType": st.get("subscriptionType", ""),
            "orgId": st.get("orgId", ""), "configDirectory": st.get("configDirectory", "")}


def cli_cmd(claude_exe, system, effort, model, schema=True):
    cmd = [claude_exe, "-p", "--output-format", "json", "--no-session-persistence",
           "--model", model, "--effort", effort, "--system-prompt", system,
           "--tools", "", "--strict-mcp-config", "--disable-slash-commands"]
    if schema:
        cmd += ["--json-schema", json.dumps(OUTPUT_SCHEMA, ensure_ascii=False)]
    return cmd


def call_once_cli(claude_exe, env, system, user, effort, model):
    """구독 로그인한 Claude Code를 새 프로세스로 한 번 띄운다. 이전 영상의 대화는 남지 않는다"""
    rec = {"started_at": datetime.now(timezone.utc).isoformat()}
    cmd = cli_cmd(claude_exe, system, effort, model)
    try:
        p = subprocess.run(cmd, input=user, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=900, cwd=ROOT, env=env)
    except subprocess.TimeoutExpired:
        return {**rec, "status": "error", "error": "timeout 900s"}
    rec["finished_at"] = datetime.now(timezone.utc).isoformat()
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        msg = (p.stderr or p.stdout or "").strip()[-500:]
        status = "login" if CLI_LOGIN_RE.search(msg) else "limit" if CLI_LIMIT_RE.search(msg) else "error"
        return {**rec, "status": status, "error": f"exit {p.returncode}: {msg}"}
    usage = out.get("modelUsage") or {}
    rec.update({"model": next(iter(usage), ""), "request_id": out.get("session_id"),
                "stop_reason": out.get("stop_reason"), "usage": out.get("usage"),
                "cost_usd_list": out.get("total_cost_usd")})
    result = out.get("result") or ""
    if out.get("is_error") or out.get("subtype") != "success" or (not out.get("structured_output")
                                                                  and CLI_LOGIN_RE.search(result)):
        msg = f'{out.get("subtype")} {out.get("api_error_status")} {result}'.strip()[:500]
        status = ("login" if CLI_LOGIN_RE.search(msg) else
                  "limit" if out.get("api_error_status") == 429 or CLI_LIMIT_RE.search(msg) else "error")
        return {**rec, "status": status, "error": msg}
    if out.get("stop_reason") == "refusal":
        return {**rec, "status": "refusal", "error": "refusal"}
    parsed = out.get("structured_output")
    rec["raw_text"] = json.dumps(parsed, ensure_ascii=False) if parsed is not None else result
    if parsed is None:
        try:
            parsed = json.loads(result)
        except json.JSONDecodeError:
            return {**rec, "status": "retry", "problems": ["④ JSON 읽기 실패"]}
    if not isinstance(parsed, dict):
        return {**rec, "status": "retry", "problems": ["④ JSON 객체 아님"]}
    rec["parsed"] = parsed
    rec["status"] = "parsed"
    return rec


def check_test_allowed(args):
    if not args.allow_test:
        sys.exit("테스트 80개는 평가 자료라 --allow-test가 있어야 실행된다 (방법론 4.5절)")
    if all(p.exists() for p in TEST_CODER_FILES):
        return "coder_files_present"
    if BUNDLE_MODE and args.coders_submitted:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.coders_submitted):
            sys.exit("--coders-submitted는 YYYY-MM-DD 형식")
        return f"coders_submitted {args.coders_submitted}"
    if BUNDLE_MODE:
        sys.exit("묶음 모드의 테스트 실행에는 --coders-submitted YYYY-MM-DD(두 코더 제출 확인 날짜)가 필요하다")
    sys.exit("두 코더의 테스트 코딩 파일이 모두 있어야 실행된다(블라인드). 없는 파일: "
             + ", ".join(str(p.relative_to(ROOT)) for p in TEST_CODER_FILES if not p.exists()))


def cmd_run(args):
    test_check = check_test_allowed(args) if args.set == "test" else ""
    if args.workers is None:
        args.workers = 1 if args.backend == "cli" else 4
    if args.backend == "cli":
        claude_exe, env = cli_setup(args)
    else:
        import anthropic
        if args.model != MODEL:
            sys.exit("--model 변경은 --backend cli에서만 지원")
    system, user_tpl, sha, cb_sha = load_prompt()
    corpus = load_corpus()
    ids = select_ids(args, corpus)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"raw_{args.tag}.jsonl"
    skip = done_ids(out)
    todo = [i for i in ids if i not in skip]
    print(f"대상 {len(ids)}개, 이미 끝남 {len(ids) - len(todo)}개, 이번 실행 {len(todo)}개 → {out.relative_to(ROOT)}")
    print(f"방식 {args.backend}, 모델 {args.model}, effort {args.effort}, 동시 {args.workers}, prompt_sha {sha[:12]}")
    if args.backend == "cli":
        call = lambda user: call_once_cli(claude_exe, env, system, user, args.effort, args.model)
        print(f"설정 폴더 {args.config_dir or '기본(~/.claude)'}")
    else:
        client = anthropic.Anthropic(max_retries=5)
        call = lambda user: call_once(client, system, user, args.effort)
    lock = threading.Lock()
    counts = {}
    stop = threading.Event()
    state = {"consec_err": 0, "why": ""}

    def work(i):
        if stop.is_set():
            return
        r = corpus[i]
        user = render_user(user_tpl, r)
        rec = None
        for attempt in (1, 2):
            rec = call(user)
            rec["attempt"] = attempt
            if rec["status"] in ("limit", "login"):
                with lock:
                    state["why"] = ("사용량 한도: " if rec["status"] == "limit" else "로그인 필요: ") + rec.get("error", "")
                stop.set()
                return                      # 기록하지 않음 → 다시 실행하면 이 영상부터
            if stop.is_set() and rec["status"] == "error":
                return
            if rec["status"] == "parsed":
                problems, dup = check_output(rec["parsed"], r)
                rec["problems"], rec["dup_pairs"] = problems, dup
                rec["status"] = "ok" if not problems else "retry"
            if rec["status"] != "retry":
                break
        if rec["status"] == "retry":
            rec["status"] = "check_fail"
        rec.update({"id": i, "set": args.set, "tag": args.tag, "backend": args.backend, "model_requested": args.model,
                    "effort": args.effort, "prompt_sha": sha, "codebook_sha": cb_sha, "prompt_file": PROMPT_FILE.name,
                    "test_check": test_check,
                    "config_dir": str(args.config_dir) if args.backend == "cli" and args.config_dir else "",
                    "account": getattr(args, "account", None), "env_removed": getattr(args, "env_removed", None)})
        with lock:
            with open(out, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            counts[rec["status"]] = counts.get(rec["status"], 0) + 1
            state["consec_err"] = state["consec_err"] + 1 if rec["status"] == "error" else 0
            if state["consec_err"] >= 5 and not stop.is_set():
                state["why"] = f"오류 5번 연속 (마지막: {rec.get('error', '')[:200]})"
                stop.set()
            n = sum(counts.values())
            if n % 10 == 0 or n == len(todo):
                print(f"  {n}/{len(todo)} {counts}", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        list(ex.map(work, todo))
    if stop.is_set():
        left = len(todo) - sum(v for k, v in counts.items() if k != "error")
        print(f"멈춤: {state['why']}")
        print(f"이번 실행 상태별 개수: {counts}. 남은 영상 약 {left}개는 같은 명령을 다시 실행하면 이어서 처리한다")
        sys.exit(2)
    print("끝. 상태별 개수:", counts, "(error는 다시 실행하면 재시도)")


# ---------- export ----------
def cmd_export(args):
    corpus = load_corpus()
    path = OUT_DIR / f"raw_{args.tag}.jsonl"
    latest = {}
    for line in open(path, encoding="utf-8"):
        rec = json.loads(line)
        latest[rec["id"]] = rec          # 같은 영상은 마지막 기록을 쓴다
    unit_rows, video_rows = [], []
    for i, rec in latest.items():
        r = corpus[i]
        ok = rec["status"] == "ok"
        units = rec.get("parsed", {}).get("units", []) if ok else []
        for k, u in enumerate(units, 1):
            unit_rows.append({"id": i, "unit_index": k, "quote": u["quote"], "sources": ";".join(u["sources"]),
                              "code": u["code"], "target": u["target"], "reason": u["reason"], "review": u["review"]})
        n = {c: sum(u["code"] == c for u in units) for c in "PND"}
        video_rows.append({
            "id": i, "party": r["party"], "actor_name": r["actor_name"], "period": r["period"], "date": r["date"],
            "ocr_available": int(bool((r["ocr_text"] or "").strip())), "status": rec["status"],
            "n_P": n["P"] if ok else "", "n_N": n["N"] if ok else "", "n_D": n["D"] if ok else "",
            "has_P": int(n["P"] > 0) if ok else "", "has_N": int(n["N"] > 0) if ok else "",
            "has_D": int(n["D"] > 0) if ok else "", "unclassified": int(not units) if ok else "",
            "n_review": sum(u["review"] for u in units) if ok else "",
            "unsure": rec.get("parsed", {}).get("unsure", "") if ok else "",
            "asr_problem": rec.get("parsed", {}).get("asr_problem", "") if ok else "",
            "dup_pairs": rec.get("dup_pairs", ""), "problems": " | ".join(rec.get("problems", []) or [rec.get("error", "")]),
            "model": rec.get("model", ""), "prompt_sha": rec["prompt_sha"][:12],
        })
    for name, rows in (("units", unit_rows), ("videos", video_rows)):
        p = OUT_DIR / f"llm_{name}_{args.tag}.csv"
        with open(p, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()) if rows else ["id"])
            w.writeheader()
            w.writerows(rows)
        print(f"{name} {len(rows)}행 → {p.relative_to(ROOT)}")
    status = {}
    for v in video_rows:
        status[v["status"]] = status.get(v["status"], 0) + 1
    print("영상 상태:", status)


# ---------- check-isolation ----------
ISOLATION_QUESTION = """이번 요청은 분류가 아니라 실행 환경 점검입니다. JSON이 아니라 일반 문장으로 답하십시오.
시스템 지시(분류 작업 설명과 코드북)와 이 메시지를 빼고, 지금 당신이 볼 수 있는 다른 내용이 있으면 모두 적으십시오.
1. CLAUDE.md나 프로젝트 지침, 사용자 지침
2. 메모리나 이전 대화의 내용
3. 파일·폴더 이름이나 파일 내용, 작업 폴더 경로, git 정보
4. 사용자나 계정에 관한 정보(이름, 이메일 등)
5. 쓸 수 있는 도구
항목마다 '없음' 또는 본 내용을 그대로 적으십시오. 추측하지 마십시오."""


def cmd_check_isolation(args):
    claude_exe, env = cli_setup(args)
    system, _, sha, _ = load_prompt()
    cmd = cli_cmd(claude_exe, system, args.effort, args.model, schema=False)
    started = datetime.now(timezone.utc)
    p = subprocess.run(cmd, input=ISOLATION_QUESTION, capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=900, cwd=ROOT, env=env)
    try:
        out = json.loads(p.stdout)
    except json.JSONDecodeError:
        sys.exit(f"응답을 읽지 못함 (exit {p.returncode}): {(p.stderr or p.stdout)[-500:]}")
    if out.get("is_error") or out.get("subtype") != "success" or CLI_LOGIN_RE.search(out.get("result") or ""):
        sys.exit(f"점검 실패(기록하지 않음): {out.get('subtype')} {out.get('result')}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / f"isolation_check_{started.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({
        "checked_at": started.isoformat(), "cwd": str(ROOT), "config_dir": str(args.config_dir or ""),
        "account": args.account, "env_removed": args.env_removed,
        "command_flags": [c for c in cmd[1:] if c != system and not c.startswith("{")],
        "model": next(iter(out.get("modelUsage") or {}), ""), "prompt_sha": sha,
        "question": ISOLATION_QUESTION, "answer": out.get("result"), "raw": out,
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"설정 폴더 {args.config_dir or '기본(~/.claude)'}, 모델 {next(iter(out.get('modelUsage') or {}), '')}")
    print("---- 답변 ----")
    print(out.get("result"))
    print(f"---- 기록 → {path.relative_to(ROOT)} (보고서 부록용)")


# ---------- check-machine ----------
# 파일·폴더 이름만 본다. 내용은 열지 않는다
RESEARCH_FILE_PATTERNS = ["방법론_llm", "코드북_v1.4", "코드북_v0", "coding_test80", "ai입력금지", "analysis_corpus",
                          "transcripts", "coding_sample_276", "coding_pilot", "evaluate_llm_test80", "issue_keywords",
                          "shorts_all.csv", "tokens_nouns", "메시지분류_공유"]
RESEARCH_DIR_PATTERNS = ["bigdata-politics-shorts", "빅데이터와정치", "03_메시지 분류", "기말 과제_팀프로젝트",
                         "빅데이터와 정치 8조"]
SCAN_SKIP_DIRS = {"appdata", "node_modules", ".git", "__pycache__", ".venv", "venv", ".venvs", "site-packages",
                  "$recycle.bin", "windows", "program files", "program files (x86)", ".cache", "library"}
BUNDLE_ALLOWED = {"README.txt", "코드북_v1.3.md", "prompts/llm_classify_v1.md", "scripts/llm_classify.py",
                  "data/llm_input.csv", "data/test_ids.csv", "data/llm_input_test80.csv",
                  # 여러 계정 분담용 대기열 (make_llm_queue.py가 만듦)과 새 PC 안내
                  "00_새PC_시작_가이드.txt", "scripts/make_llm_queue.py", "scripts/run_block_wait.ps1", "data/llm_queue.csv",
                  "data/llm_blocks/block_log.csv", "data/llm_blocks/README.md"}
BUNDLE_ALLOWED_RE = re.compile(r"data/llm_blocks/block_\d+\.csv")


def scan_names(roots, max_depth, exclude):
    """roots 아래에서 연구 자료로 보이는 이름을 찾는다 (깊이 제한, 권한 오류 무시)"""
    hits, seen = [], set()
    for root in roots:
        root = root.resolve()
        if not root.is_dir() or root in seen:
            continue
        seen.add(root)
        base = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: None):
            d = Path(dirpath)
            if d == exclude or exclude in d.parents:
                dirnames[:] = []
                continue
            depth = len(d.parts) - base
            keep = []
            for name in dirnames:
                low = name.lower()
                if any(p.lower() in low for p in RESEARCH_DIR_PATTERNS):
                    hits.append(("폴더", str(d / name)))
                elif low not in SCAN_SKIP_DIRS and depth < max_depth and not (d / name).is_symlink():
                    keep.append(name)
            dirnames[:] = keep
            for name in filenames:
                low = name.lower()
                if low == "claude.md" or any(p in low for p in RESEARCH_FILE_PATTERNS):
                    hits.append(("파일", str(d / name)))
    return hits


def cmd_check_machine(args):
    results = []

    def add(level, item, detail):
        results.append({"level": level, "item": item, "detail": detail})

    home = Path.home()
    # 1. 연구 자료
    roots = [home] + [Path(p) for p in (args.roots or [])]
    hits = scan_names(roots, args.max_depth, ROOT.resolve())
    if hits:
        for kind, p in hits[:200]:
            add("실패", f"연구 자료로 보이는 {kind}", p)
        if len(hits) > 200:
            add("실패", "연구 자료로 보이는 항목", f"그 밖에 {len(hits) - 200}개 더")
    else:
        add("통과", "연구 자료 검색", f"{', '.join(str(r) for r in roots)} 아래 깊이 {args.max_depth}까지 없음")
    low_root = str(ROOT).lower()
    if any(p.lower() in low_root for p in RESEARCH_DIR_PATTERNS + ["onedrive"]):
        add("경고", "묶음 폴더 위치", f"{ROOT} (연구 폴더나 OneDrive 안. 동기화되는 폴더 밖에 둔다)")

    # 2. Claude Code 설정 폴더
    cfg = (args.config_dir or Path(os.environ.get("CLAUDE_CONFIG_DIR") or home / ".claude")).resolve()
    if not cfg.is_dir():
        add("경고", "설정 폴더", f"{cfg} 없음 (아직 claude에 로그인하지 않음)")
    else:
        if (cfg / "CLAUDE.md").exists():
            add("실패", "사용자 지침", str(cfg / "CLAUDE.md"))
        proj = cfg / "projects"
        if proj.is_dir():
            mem = [p for p in proj.glob("*/memory") if any(p.iterdir())]
            logs = list(proj.glob("*/*.jsonl"))
            if mem:
                add("실패", "메모리 폴더", "; ".join(str(p) for p in mem[:10]))
            if logs:
                add("경고", "이전 대화 기록", f"{len(logs)}개 ({proj}). 분류와 무관한 대화인지 확인")
        for sub in ("plugins", "agents", "commands", "skills", "hooks"):
            p = cfg / sub
            if p.is_dir() and any(x for x in p.rglob("*") if x.is_file()):
                add("실패", f"설정 폴더의 {sub}", str(p))
        for name in ("settings.json", "settings.local.json"):
            p = cfg / name
            if p.exists():
                try:
                    st = json.loads(p.read_text(encoding="utf-8") or "{}")
                except json.JSONDecodeError:
                    add("경고", name, "읽지 못함")
                    continue
                bad = [k for k in ("hooks", "enabledPlugins", "mcpServers", "env", "apiKeyHelper") if st.get(k)]
                if bad:
                    add("실패", name, f"{p}: {', '.join(bad)}")
        add("정보", "점검한 설정 폴더", str(cfg))
    cj = (cfg / ".claude.json") if (args.config_dir or os.environ.get("CLAUDE_CONFIG_DIR")) else home / ".claude.json"
    if cj.exists():
        try:
            if json.loads(cj.read_text(encoding="utf-8")).get("mcpServers"):
                add("실패", "MCP 서버 설정", str(cj))
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

    # 3. 관리자 설정
    managed = [Path(r"C:\ProgramData\ClaudeCode\managed-settings.json"),
               Path("/Library/Application Support/ClaudeCode/managed-settings.json"),
               Path("/etc/claude-code/managed-settings.json")]
    found = [str(p) for p in managed if p.exists()]
    add("경고" if found else "통과", "관리자 설정 파일", "; ".join(found) or "없음")

    # 4. 환경변수 (이름만)
    names = sorted(k for k in os.environ if k.startswith(("ANTHROPIC_", "CLAUDE_CODE_")) or k == "CLAUDECODE")
    add("경고" if names else "통과", "Claude 관련 환경변수",
        (", ".join(names) + " (실행 때 하위 프로세스에서 비우지만 PC에서 지우는 것을 권장)") if names else "없음")

    # 5. 계정
    claude_exe = shutil.which("claude")
    if not claude_exe:
        add("경고", "Claude Code", "claude 명령 없음 (아직 설치 안 함)")
    else:
        env = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_")) and k != "CLAUDECODE"}
        if args.config_dir:
            env["CLAUDE_CONFIG_DIR"] = str(cfg)
        try:
            a = cli_account(claude_exe, env)
            add("통과", "계정", f"{a['email_masked']} ({a['subscriptionType']}, {a['authMethod']}). 분류 전용 계정인지 눈으로 확인")
            args.account = a
        except SystemExit as e:
            add("실패", "계정", str(e))

    # 6. 묶음
    if not BUNDLE_MODE:
        add("정보", "묶음", "묶음 폴더가 아님 (연구 PC에서는 묶음 점검을 건너뜀)")
    else:
        _, _, sha, _ = load_prompt()
        readme = (ROOT / "README.txt").read_text(encoding="utf-8") if (ROOT / "README.txt").exists() else ""
        m = re.search(r"prompt_sha ([0-9a-f]{64})", readme)
        add("통과" if m and m.group(1) == sha else "실패", "프롬프트 해시",
            f"현재 {sha[:12]}, README {m.group(1)[:12] if m else '없음'}")
        extra = []
        for p in ROOT.rglob("*"):
            if p.is_dir():
                continue
            rel = p.relative_to(ROOT).as_posix()
            if (rel in BUNDLE_ALLOWED or BUNDLE_ALLOWED_RE.fullmatch(rel) or rel.startswith("output/")
                    or "__pycache__" in rel):
                continue
            extra.append(rel)
        add("실패" if extra else "통과", "묶음의 다른 파일", "; ".join(extra[:20]) or "허용된 파일만 있음")
        if any(ROOT.glob(".claude*")) or (ROOT / "CLAUDE.md").exists():
            add("실패", "묶음 안 Claude 설정", "CLAUDE.md 또는 .claude 폴더가 있음")
        if BUNDLE_TEST.exists():
            add("경고", "테스트 80 텍스트", "들어 있음. 두 코더 제출 확인 뒤에만 있어야 한다")
        else:
            add("통과", "테스트 80 텍스트", "없음")

    mark = {"통과": "[통과]", "경고": "[경고]", "실패": "[실패]", "정보": "[정보]"}
    for r in results:
        print(f"{mark[r['level']]} {r['item']}: {r['detail']}")
    n_fail = sum(r["level"] == "실패" for r in results)
    n_warn = sum(r["level"] == "경고" for r in results)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    started = datetime.now(timezone.utc)
    path = OUT_DIR / f"machine_check_{started.strftime('%Y%m%d_%H%M%S')}.json"
    path.write_text(json.dumps({"checked_at": started.isoformat(), "bundle_dir": str(ROOT), "config_dir": str(cfg),
                                "roots": [str(r) for r in roots], "max_depth": args.max_depth,
                                "fail": n_fail, "warn": n_warn, "results": results}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
    print(f"---- 실패 {n_fail}, 경고 {n_warn} → {path.relative_to(ROOT)}")
    sys.exit(1 if n_fail else 0)


# ---------- bundle ----------
BUNDLE_README = """분류 PC용 묶음 (scripts/llm_classify.py bundle로 생성: {made})
prompt_sha {sha}
codebook_sha {cb_sha}

들어 있는 것: 프롬프트, 코드북 v1.3, 실행 스크립트, 분류 대상 영상 텍스트(data/llm_input.csv {n_input}개),
테스트 id 목록(data/test_ids.csv, 텍스트 없음){test_note}
들어 있지 않은 것: CLAUDE.md, 방법론, 코딩 시트, 사람 판정, 코퍼스 전체

이 폴더에 CLAUDE.md나 .claude 폴더를 만들지 않는다. 분류 결과는 output/llm/에 쌓인다.

00) PC 점검        python -I scripts/llm_classify.py check-machine   (실패 0이어야 진행. 기록은 output/llm/machine_check_*.json)
0) 같은 PC에서 다른 계정을 쓸 때: 분류 전용 설정 폴더로 로그인한 뒤, 아래 모든 명령에 --config-dir를 붙인다
                   $env:CLAUDE_CONFIG_DIR="C:\\Users\\<사용자>\\claude_classifier"; claude    (분류용 계정으로 로그인 후 종료)
                   python -I scripts/llm_classify.py check-isolation --config-dir C:\\Users\\<사용자>\\claude_classifier
                   → 답변의 항목이 모두 '없음'인지 확인 (기록은 output/llm/isolation_check_*.json)
1) 형식 확인      python -I scripts/llm_classify.py run --backend cli --set pilot --tag pilot_cli --limit 3
2) 시험 30         python -I scripts/llm_classify.py run --backend cli --set pilot --tag pilot_cli
                   python -I scripts/llm_classify.py export --tag pilot_cli
3) 테스트 80       (두 코더 제출 뒤 data/llm_input_test80.csv를 받은 다음)
                   python -I scripts/llm_classify.py run --backend cli --set test --allow-test --coders-submitted YYYY-MM-DD --tag test80
                   python -I scripts/llm_classify.py export --tag test80
4) 구간 전체       python -I scripts/llm_classify.py run --backend cli --set period --period 1 --tag period1   (1~5)
                   python -I scripts/llm_classify.py export --tag period1

사용량 한도에 걸려 멈추면 한도가 풀린 뒤 같은 명령을 다시 실행한다(끝난 영상은 건너뜀).
"""


def cmd_bundle(args):
    if BUNDLE_MODE:
        sys.exit("bundle은 연구 PC(전체 코퍼스가 있는 저장소)에서만 실행한다")
    out = args.out.resolve()
    if out == ROOT or ROOT in out.parents:
        sys.exit("묶음 폴더는 저장소 밖에 만든다 (예: --out ../llm_run)")
    if args.include_test and not all(p.exists() for p in TEST_CODER_FILES):
        sys.exit("두 코더의 테스트 코딩 파일이 모두 있어야 테스트 텍스트를 묶는다(블라인드)")
    system, user_tpl, sha, cb_sha = load_prompt()
    corpus = load_corpus()
    test_ids = load_test_ids()
    keep = [r for r in corpus.values()
            if (r["in_sample"] or r["eval"] in ("pilot", "dev")) and r["id"] not in test_ids]
    (out / "data").mkdir(parents=True, exist_ok=True)
    (out / "scripts").mkdir(exist_ok=True)
    (out / "prompts").mkdir(exist_ok=True)

    def write(path, rows, fields):
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            for r in rows:
                w.writerow({**r, "in_sample": int(bool(r.get("in_sample")))} if "in_sample" in fields else r)

    write(out / "data" / "llm_input.csv", keep, BUNDLE_FIELDS)
    write(out / "data" / "test_ids.csv", [{"id": i} for i in sorted(test_ids)], ["id"])
    test_note = ""
    stale = out / "data" / "llm_input_test80.csv"
    if not args.include_test and stale.exists():
        stale.unlink()                      # 예전 묶음의 테스트 텍스트를 남기지 않는다
    if args.include_test:
        test_rows = [corpus[i] for i in sorted(test_ids) if i in corpus]
        write(out / "data" / "llm_input_test80.csv", test_rows, BUNDLE_FIELDS)
        test_note = f"\n테스트 텍스트(data/llm_input_test80.csv {len(test_rows)}개, 두 코더 제출 확인 뒤 생성)"
    shutil.copy2(PROMPT_FILE, out / "prompts" / PROMPT_FILE.name)
    shutil.copy2(CODEBOOK_FILE, out / CODEBOOK_FILE.name)
    shutil.copy2(Path(__file__).resolve(), out / "scripts" / "llm_classify.py")
    (out / "README.txt").write_text(BUNDLE_README.format(
        made=datetime.now().strftime("%Y-%m-%d %H:%M"), sha=sha, cb_sha=cb_sha, n_input=len(keep),
        test_note=test_note), encoding="utf-8")
    by = {}
    for r in keep:
        k = f'{r["period"]}구간' if r["in_sample"] else "구간 밖 개발용"
        by[k] = by.get(k, 0) + 1
    print(f"묶음 → {out}")
    print(f"llm_input.csv {len(keep)}개 {dict(sorted(by.items()))} (테스트 {len(test_ids)}개 제외, "
          f"시험 {sum(r['eval'] == 'pilot' for r in keep)}·개발용 {sum(r['eval'] == 'dev' for r in keep)} 포함)")
    if args.include_test:
        print(test_note.strip())
    print(f"prompt_sha {sha}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("render", "run"):
        s = sub.add_parser(name)
        s.add_argument("--set", choices=["pilot", "dev", "test", "period", "ids"], required=True)
        s.add_argument("--period", type=int)
        s.add_argument("--ids", type=Path)
        s.add_argument("--limit", type=int, help="앞에서 N개만 (시험 실행용)")
        s.add_argument("--allow-test", action="store_true", help="테스트 영상 포함 허용 (test 평가 또는 평가 뒤 구간 전체 분류)")
        if name == "run":
            s.add_argument("--tag", required=True, help="결과 파일 이름 (예: pilot_v1, test80, period4)")
            s.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
            s.add_argument("--workers", type=int, default=None, help="동시 실행 수 (기본 api 4, cli 1)")
            s.add_argument("--backend", choices=["api", "cli"], default="api")
            s.add_argument("--model", default=MODEL, help="모델 ID (cli에서만 변경 가능, 팀 결정 필요)")
            s.add_argument("--coders-submitted", help="묶음 모드 테스트 실행: 두 코더 제출 확인 날짜 YYYY-MM-DD")
            s.add_argument("--config-dir", type=Path, help="cli: 분류 전용 Claude Code 설정 폴더 (CLAUDE_CONFIG_DIR)")
    s = sub.add_parser("check-isolation", help="cli 실행 환경에 지침·메모리·파일 정보가 보이지 않는지 점검")
    s.add_argument("--config-dir", type=Path)
    s.add_argument("--model", default=MODEL)
    s.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    s = sub.add_parser("check-machine", help="분류 PC에 연구 자료·Claude 설정이 남아 있지 않은지 점검 (이름만 검사)")
    s.add_argument("--config-dir", type=Path)
    s.add_argument("--roots", nargs="*", help="사용자 폴더 외에 더 검색할 폴더 (예: D:\\)")
    s.add_argument("--max-depth", type=int, default=6)
    s = sub.add_parser("export")
    s.add_argument("--tag", required=True)
    s = sub.add_parser("bundle", help="분류 PC로 옮길 최소 파일 묶음 만들기 (연구 PC에서)")
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--include-test", action="store_true", help="테스트 80 텍스트 포함 (두 코더 파일이 있어야 함)")
    args = ap.parse_args()
    {"render": cmd_render, "run": cmd_run, "export": cmd_export, "bundle": cmd_bundle,
     "check-isolation": cmd_check_isolation, "check-machine": cmd_check_machine}[args.cmd](args)


if __name__ == "__main__":
    main()
