# ChatGPT로 메시지 분류 나눠 돌리기 (팀원용 안내)

> 2026-12-07 작성 (원석·Claude). 3,520개 중 일부를 ChatGPT로 분류할 때 따르는 절차다. 아직 팀이 이 방식을 쓰기로 정하지는 않았다.
> 원칙: **Claude와 같은 프롬프트, 같은 코드북, 같은 출력 형식**으로 돌리고, **검증을 통과한 뒤에만** 본 분류에 쓴다.

## 한눈에 보기

| 단계 | 누가 | 할 일 | 통과 조건 |
|---|---|---|---|
| 0 | 원석 | 입력 파일 만들어 전달 (아래 '받는 파일') | – |
| 1 | 팀원 | **테스트 80개**를 ChatGPT로 분류해 결과 JSONL 제출 | – |
| 2 | 원석 | 정답지와 비교 (`evaluate_llm_test80.py`) | 라벨별 F1 ≥ .70, κ CI가 사람–사람 κ CI와 겹침 (Claude와 같은 사전 기준) |
| 3 | 원석 | 남은 영상을 **구간 × 정당 칸 안에서 무작위로** Claude/ChatGPT에 배정 (시드 고정, 배정표 저장) | – |
| 4 | 팀원 | 배정받은 영상 분류 | – |
| 5 | 둘 다 | 무작위 200~300개는 **두 모델 모두** 분류해 모델 간 κ 보고 | – |

2단계를 통과하지 못하면 ChatGPT 결과는 본 분류에 쓰지 않는다. **구간별·정당별로 통째로 나누지 않는다**(모델 차이가 정당·구간 차이로 보인다).

## 받는 파일 (원석이 만들어 줌)

```powershell
python -I scripts/llm_classify.py render --set test
python -I scripts/llm_classify.py render --set ids --ids data/llm_ids_gpt.csv
```

- `output/llm/system_prompt_rendered.txt`: 시스템 프롬프트 전문 (연구 지시 + 코드북 v1.3). **한 글자도 고치지 않는다**
- `output/llm/render_test.jsonl`, `render_ids.jsonl`: 한 줄에 영상 하나 `{"id": ..., "user": ...}`. `user`가 그 영상에 보낼 메시지 전문
- 정답지·코더 시트(`_AI입력금지`)는 주지 않는다. 팀원도 열지 않는다

## 실행 설정 (꼭 지킬 것)

1. **모델 고정:** 하나의 모델 ID를 정해 끝까지 쓴다. 이름과 설정(추론 강도 등)을 기록한다. 중간에 바꾸지 않는다
2. **영상 1개 = 새 요청 1번:** 앞 영상의 대화가 남으면 안 된다. 웹 채팅에 이어서 붙여 넣는 방식은 쓰지 않는다
3. **계정:** 연구 논의에 쓴 적 없는 계정. 메모리·기록·학습 사용 끔
4. **출력:** 아래 JSON 스키마를 `--output-schema`로 강제한다
5. **블라인드:** 실행 중 분류 내용을 읽지 않는다. 결과는 파일로만 넘긴다

## 실행 방법: 구독 요금제 안에서 (추가 비용 없음)

Claude 쪽이 구독 계정의 `claude -p`를 쓰듯, ChatGPT 쪽은 **ChatGPT 구독 계정으로 로그인한 Codex CLI**의 `codex exec`를 영상마다 한 번씩 새로 띄운다. API 키와 사용료가 필요 없고, 사용량은 ChatGPT 요금제 한도에서 빠진다. 수천 개를 웹 화면에 붙여 넣는 방식은 실수가 나고 실행 기록이 남지 않아 쓰지 않는다.

**준비 (처음 한 번)**

```powershell
npm install -g @openai/codex
```

```powershell
codex login
```

로그인 창에서 'ChatGPT로 로그인'을 고른다(API 키 로그인 아님). 그다음 `codex exec --help`로 아래에 쓴 옵션(`--output-schema`, `-m`, `--skip-git-repo-check`, `--sandbox`)이 있는지 확인한다. Codex 버전에 따라 이름이 다르면 그에 맞춰 고치고, 고친 내용을 기록한다.

**폴더 구성:** 아무것도 없는 새 폴더(예: `C:\gpt_run`)에 받은 파일만 넣는다. Codex는 실행 폴더의 `AGENTS.md` 같은 파일을 읽으므로, 연구 저장소 안에서 실행하지 않는다.

```text
C:\gpt_run\
  system_prompt_rendered.txt
  render_test.jsonl          (또는 render_ids.jsonl)
  schema.json                (아래 '출력 스키마'를 그대로 저장)
  run_codex.py               (아래 스크립트)
```

**실행 스크립트 `run_codex.py`**

```python
"""render_*.jsonl의 영상마다 codex exec를 새로 띄워 분류한다. 끝난 영상은 건너뛰고 이어서 돈다.
사용: python -I run_codex.py render_test.jsonl raw_gpt_test80.jsonl 모델ID
"""
import json, subprocess, sys, tempfile, os
from datetime import datetime, timezone
from pathlib import Path

src, out, model = sys.argv[1], sys.argv[2], sys.argv[3]
here = Path(__file__).resolve().parent
system = (here / "system_prompt_rendered.txt").read_text(encoding="utf-8")
done = set()
if Path(out).exists():
    for line in open(out, encoding="utf-8"):
        try:
            r = json.loads(line)
            if r["status"] in ("ok", "refusal"):
                done.add(r["id"])
        except Exception:
            pass

def classify(user):
    prompt = system + "\n\n---\n\n" + user
    with tempfile.TemporaryDirectory() as tmp:
        last = Path(tmp) / "last.json"
        p = subprocess.run(
            ["codex", "exec", "-m", model, "--skip-git-repo-check", "--sandbox", "read-only",
             "--output-schema", str(here / "schema.json"), "--output-last-message", str(last), "-"],
            input=prompt, text=True, encoding="utf-8", capture_output=True, cwd=tmp, timeout=600)
        if p.returncode != 0 or not last.exists():
            raise RuntimeError(p.stderr[-500:])
        return json.loads(last.read_text(encoding="utf-8"))

rows = [json.loads(l) for l in open(src, encoding="utf-8")]
fails = 0
with open(out, "a", encoding="utf-8") as f:
    for i, r in enumerate(rows, 1):
        if r["id"] in done:
            continue
        rec = {"id": r["id"], "model": model, "backend": "codex-cli"}
        for attempt in (1, 2):
            try:
                rec.update(status="ok", response=classify(r["user"]))
                break
            except Exception as e:
                rec.update(status="error", response=None, error=str(e))
        rec["ts"] = datetime.now(timezone.utc).isoformat()
        f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
        fails = fails + 1 if rec["status"] == "error" else 0
        print(f"{i}/{len(rows)} {rec['status']}")   # 분류 내용은 화면에 내지 않는다
        if fails >= 5:
            sys.exit("오류 5번 연속: 사용량 한도일 수 있음. 한도가 풀린 뒤 같은 명령을 다시 실행하면 이어서 돈다")
```

**실행**

```powershell
cd C:\gpt_run
```

```powershell
python -I run_codex.py render_test.jsonl raw_gpt_test80.jsonl 모델ID
```

- `모델ID` 자리에 `codex exec --help`나 Codex 설정에서 확인한 모델 이름을 넣고, 끝까지 같은 값을 쓴다
- 사용량 한도에 걸리면 스크립트가 멈춘다. 한도가 풀린 뒤 같은 명령을 다시 실행하면 끝난 영상은 건너뛴다
- 시험 삼아 처음 3개만 돌려 `raw_gpt_test80.jsonl`의 `status`가 `ok`인지 확인한 뒤 전체를 돌린다(내용은 읽지 않는다)

**Claude 쪽과 다른 점 (보고서 한계에 적음)**
- `claude -p`는 시스템 프롬프트를 연구 프롬프트로 통째로 바꾸지만, Codex는 자체 기본 지시가 남은 채 연구 프롬프트를 사용자 메시지로 받는다
- Codex는 코딩 도구라 파일·명령 도구가 있다. 빈 임시 폴더에서 읽기 전용(`--sandbox read-only`)으로 돌려 영향을 줄인다

## 보내는 내용

**시스템 메시지** = `system_prompt_rendered.txt` 전체

**사용자 메시지** = 각 줄의 `user` 값 그대로. 모양은 다음과 같다.

```text
다음 숏츠 한 개를 코드북에 따라 분류하고, 지정된 JSON 형식으로만 답하십시오.

[메타데이터]
게시 정당: {party}
채널: {actor_name}
게시일: {date}
구간: {period_label}

[제목]
{title}

[음성 자막]
{speech}

[화면 글자(OCR)]
{ocr}
```

**출력 스키마** (`scripts/llm_classify.py`의 `OUTPUT_SCHEMA`와 같음)

```json
{
  "type": "object",
  "properties": {
    "units": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "quote":   {"type": "string"},
          "sources": {"type": "array", "items": {"type": "string", "enum": ["title", "speech", "ocr"]}},
          "target":  {"type": "string"},
          "reason":  {"type": "string"},
          "code":    {"type": "string", "enum": ["P", "N", "D"]},
          "review":  {"type": "integer", "enum": [0, 1]}
        },
        "required": ["quote", "sources", "target", "reason", "code", "review"],
        "additionalProperties": false
      }
    },
    "unsure":      {"type": "integer", "enum": [0, 1]},
    "asr_problem": {"type": "integer", "enum": [0, 1]}
  },
  "required": ["units", "unsure", "asr_problem"],
  "additionalProperties": false
}
```

## 제출하는 결과

`output/llm/raw_gpt_<tag>.jsonl`, 한 줄에 영상 하나:

```json
{"id": "영상id", "model": "사용한 모델 ID", "status": "ok", "response": { ...위 스키마의 JSON... }, "ts": "2026-12-08T10:00:00+09:00"}
```

- 오류·거절이면 `status`를 `error`나 `refusal`로 두고 `response`는 비운다. 한 번만 다시 시도한다
- 함께 제출: 모델 ID, 설정값, 실행 날짜와 시간, 영상 수, 오류 수 (→ `LLM_실행환경.md`에 원석이 옮김)
- 원석이 결과를 Claude 결과와 같은 형식(`llm_units_*.csv`, `llm_videos_*.csv`)으로 바꾸고 `model` 열을 붙인다. quote 원문 대조 같은 자동 점검도 Claude와 똑같이 적용한다

## 보고서에 적을 것

두 모델의 실행 환경, 테스트 80 검증 결과, 무작위 배정 방식, 모델 간 일치도(κ), 모델별로 따로 계산한 주요 결과(정당별 P·N 포함률)의 방향이 같은지.
