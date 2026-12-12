"""Claude Code 대화 기록(JSONL)을 읽기 쉬운 Markdown으로 바꾼다 (보고서 부록: 생성형 AI 사용 프롬프트와 검증 과정).

입력 : Claude Code가 저장한 세션 기록 폴더 (~/.claude/projects/<이 폴더 이름>/*.jsonl)
출력 : <out>/md/<날짜>_<세션id 앞 8자>_<제목>.md, <out>/index.md (세션 목록)
규칙 : 사용자 메시지와 Claude의 답은 전문, 도구 호출은 이름과 입력(최대 1,500자), 도구 결과는 앞 800자만 남긴다.
       Claude의 내부 추론(thinking)과 앱 내부 기록(api-request 등)은 넣지 않는다.
       이메일 주소는 [email]로 가린다.
       --full : 도구 입력·결과도 자르지 않고 전문을 남긴다
       --since: 이 시각(UTC, 예 2026-12-06T09:54:09) 이후 메시지만 남긴다. 그 뒤 메시지가 없는 세션은 건너뛴다

실행 : python -I scripts/export_claude_transcripts.py --src <세션 폴더> --out <출력 폴더> [--full] [--since <UTC 시각>]
"""
import argparse
import json
import re
from pathlib import Path

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
TOOL_IN_MAX = 1500
TOOL_OUT_MAX = 800


def clip(s, n):
    s = s if isinstance(s, str) else json.dumps(s, ensure_ascii=False)
    return s if n is None or len(s) <= n else s[:n] + f"\n… (이하 {len(s) - n:,}자 생략)"


def block_text(content):
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if b.get("type") == "text":
            out.append(b.get("text", ""))
    return "\n".join(out)


def convert(path, since="", tool_in=TOOL_IN_MAX, tool_out=TOOL_OUT_MAX):
    title, first_ts, lines = None, None, []
    for raw in path.open(encoding="utf-8"):
        try:
            d = json.loads(raw)
        except json.JSONDecodeError:
            continue
        t = d.get("type")
        if t == "custom-title" and d.get("customTitle"):
            title = d["customTitle"]
        if t not in ("user", "assistant"):
            continue
        raw_ts = (d.get("timestamp") or "")[:19]
        if since and raw_ts < since:
            continue
        ts = raw_ts.replace("T", " ")
        first_ts = first_ts or ts
        side = " (하위 에이전트)" if d.get("isSidechain") else ""
        content = d.get("message", {}).get("content")
        if t == "user":
            if isinstance(content, list) and all(b.get("type") == "tool_result" for b in content):
                for b in content:
                    res = b.get("content")
                    res = block_text(res) if isinstance(res, list) else (res or "")
                    lines.append(f"<details><summary>도구 결과{side}</summary>\n\n```\n{clip(res, tool_out)}\n```\n</details>\n")
                continue
            txt = block_text(content).strip()
            if txt:
                lines.append(f"### 👤 사용자{side} · {ts}\n\n{txt}\n")
        else:
            for b in content or []:
                if b.get("type") == "text" and b.get("text", "").strip():
                    lines.append(f"### 🤖 Claude{side} · {ts}\n\n{b['text'].strip()}\n")
                elif b.get("type") == "tool_use":
                    lines.append(f"**도구 호출{side}: `{b.get('name')}`**\n\n```json\n{clip(b.get('input'), tool_in)}\n```\n")
    body = EMAIL.sub("[email]", "\n".join(lines))
    return title or "(제목 없음)", first_ts or "", body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--since", default="")
    a = ap.parse_args()
    md_dir = a.out / "md"
    md_dir.mkdir(parents=True, exist_ok=True)
    index = []
    for p in sorted(a.src.glob("*.jsonl")):
        lim = (None, None) if a.full else (TOOL_IN_MAX, TOOL_OUT_MAX)
        title, ts, body = convert(p, a.since.replace(" ", "T")[:19], *lim)
        if not body.strip():
            continue
        safe = re.sub(r'[\\/:*?"<>|\s]+', "_", title)[:60]
        name = f"{ts[:10]}_{p.stem[:8]}_{safe}.md"
        (md_dir / name).write_text(f"# {title}\n\n- 세션 ID: `{p.stem}`\n- 첫 메시지: {ts} (UTC)\n\n---\n\n{body}", encoding="utf-8")
        index.append((ts, title, name, p.stem))
    index.sort()
    rows = "\n".join(f"| {i + 1} | {ts} | {t} | [{n}](md/{n}) |" for i, (ts, t, n, _) in enumerate(index))
    (a.out / "index.md").write_text(
        "# Claude Code 대화 기록 목록\n\n시간은 UTC. 생성: `scripts/export_claude_transcripts.py`"
        + (f" --since {a.since}" if a.since else "") + (" --full" if a.full else "") + "\n\n"
        f"| # | 시작 | 제목 | 파일 |\n|---|---|---|---|\n{rows}\n", encoding="utf-8")
    print(f"세션 {len(index)}개 변환")


if __name__ == "__main__":
    main()
