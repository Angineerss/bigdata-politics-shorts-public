---
name: github
description: 이 프로젝트의 바뀐 파일을 커밋하고 GitHub(origin/main)에 푸시한다. 사용자가 /github 라고 입력할 때만 쓴다.
disable-model-invocation: true
argument-hint: "[커밋 메시지 요약 (선택)]"
---

# /github — 커밋 + 푸시

1. `git status --short`와 `git diff --stat`으로 바뀐 파일을 확인한다.
2. 커밋에서 빼는 것:
   - 비밀 정보(.env, API 키, `.claude/settings.local.json`)
   - 다른 세션이 아직 고치는 중인 파일 — 이번 대화에서 바꾸지 않았고 용도가 불분명한 변경은 사용자에게 물어본다
3. 커밋 메시지: 한국어. 첫 줄은 무엇을 했는지 한 줄, 빈 줄 다음에 `- ` 목록으로 주요 변경. `$ARGUMENTS`가 있으면 첫 줄에 반영한다. 마지막 줄은 시스템이 지정한 Co-Authored-By 줄.
4. 파일을 이름으로 지정해 `git add` (`git add -A` 금지) → `git commit` → `git push origin main`.
5. `git status -sb` 첫 줄이 `## main...origin/main`(앞섬/뒤처짐 없음)인지 확인하고, 커밋 해시와 포함한 파일 목록을 보고한다.
6. 푸시가 거절되면(원격이 앞섬) 강제 푸시하지 말고 사용자에게 알린다.
