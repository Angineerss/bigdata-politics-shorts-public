"""남은 선거 구간 영상을 무작위 대기열로 만들고 묶음(block)으로 자른다 (여러 계정 분담용)

왜: 같은 모델·프롬프트를 여러 계정으로 나눠 돌릴 때, 계정이 특정 구간·정당과 겹치지 않게 한다.
    구간 × 정당 칸마다 영상을 섞은 뒤 칸을 비율대로 번갈아 이어 붙이므로, 어느 묶음이든
    모든 칸이 전체 비율과 비슷하게 섞인다. 계정 수는 미리 정하지 않는다: 계정은 다음 차례의
    묶음을 가져가 돌리고, 누가 돌렸는지는 data/llm_blocks/block_log.csv에 적는다.

사용 (분류 PC의 묶음 폴더 또는 연구 PC, 이 파일을 scripts/에 둔다)
  python -I scripts/make_llm_queue.py --done output/llm/raw_period1.jsonl output/llm/raw_period2.jsonl ...
  python -I scripts/make_llm_queue.py --done output/llm/raw_*.jsonl --block-size 250 --seed 2026

  --done : 이미 분류한 결과 JSONL(여러 개). status가 ok·check_fail·refusal인 영상은 대기열에서 뺀다
           (llm_classify.py run이 '끝난 영상'으로 치는 기준과 같다)

결과
  data/llm_queue.csv            순번, 묶음, id, 구간, 정당 (대기열 전체)
  data/llm_blocks/block_NN.csv  묶음마다 id 목록 → llm_classify.py run --set ids --ids 이 파일 --allow-test
  data/llm_blocks/block_log.csv 묶음별 실행 기록 양식 (계정·설정 폴더·tag·날짜를 사람이 채움)
  data/llm_blocks/README.md     만든 조건(시드, 묶음 크기, 뺀 영상 수, 해시)

한 번 만들고 실행을 시작하면 다시 만들지 않는다 (다시 만들면 순서가 바뀜). 이미 있으면 --force가 있어야 덮어쓴다.
"""
import argparse
import csv
import glob
import hashlib
import json
import random
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm_classify as lc  # noqa: E402  (코퍼스·구간·in_sample 판정을 분류 스크립트와 똑같이 쓴다)

DONE_STATUS = {"ok", "check_fail", "refusal"}


def read_done(patterns):
    done, files = set(), []
    for pat in patterns:
        for p in sorted(glob.glob(pat)) or [pat]:
            path = Path(p)
            if not path.exists():
                sys.exit(f"--done 파일 없음: {p}")
            files.append(path)
            for line in open(path, encoding="utf-8"):
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if rec.get("status") in DONE_STATUS:
                    done.add(str(rec["id"]).strip())
    return done, files


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--done", nargs="*", default=[], help="이미 분류한 raw_*.jsonl")
    ap.add_argument("--block-size", type=int, default=250)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--force", action="store_true", help="이미 만든 대기열을 덮어씀 (실행 시작 전에만)")
    args = ap.parse_args()

    out_queue = lc.ROOT / "data" / "llm_queue.csv"
    out_dir = lc.ROOT / "data" / "llm_blocks"
    if out_queue.exists() and not args.force:
        sys.exit(f"{out_queue.relative_to(lc.ROOT)}가 이미 있음. 실행을 시작한 뒤에는 다시 만들지 않는다 (--force)")

    corpus = lc.load_corpus()
    sample = [r for r in corpus.values() if r["in_sample"]]
    done, files = read_done(args.done)
    remain = [r for r in sample if r["id"] not in done]
    unknown_done = done - {r["id"] for r in sample}

    # 칸(구간 × 정당)마다 섞고, 칸 안 k번째 영상에 (k + u) / n 키를 줘서 정렬 → 칸이 비율대로 번갈아 나온다
    rng = random.Random(args.seed)
    cells = defaultdict(list)
    for r in sorted(remain, key=lambda r: r["id"]):
        cells[(r["period"], r["party"])].append(r)
    keyed = []
    for cell in sorted(cells):
        items = cells[cell]
        rng.shuffle(items)
        u = rng.random()
        n = len(items)
        keyed += [((k + u) / n, rng.random(), r) for k, r in enumerate(items)]
    keyed.sort(key=lambda t: (t[0], t[1]))
    queue = [t[2] for t in keyed]

    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("block_*.csv"):
        if old.name != "block_log.csv":
            old.unlink()
    n_blocks = (len(queue) + args.block_size - 1) // args.block_size
    with open(out_queue, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["order", "block", "id", "period", "party", "eval"])
        for i, r in enumerate(queue, 1):
            w.writerow([i, f"block_{(i - 1) // args.block_size + 1:02d}", r["id"], r["period"], r["party"], r["eval"]])
    for b in range(n_blocks):
        chunk = queue[b * args.block_size:(b + 1) * args.block_size]
        with open(out_dir / f"block_{b + 1:02d}.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id"])
            w.writerows([[r["id"]] for r in chunk])
    log = out_dir / "block_log.csv"
    if not log.exists() or args.force:
        with open(log, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["block", "n", "account", "pc", "config_dir", "tag", "start", "end", "ok", "check_fail", "note"])
            for b in range(n_blocks):
                n = len(queue[b * args.block_size:(b + 1) * args.block_size])
                w.writerow([f"block_{b + 1:02d}", n, "", "", "", f"q{b + 1:02d}", "", "", "", "", ""])

    ids_txt = "\n".join(r["id"] for r in queue)
    done_txt = "\n".join(sorted(done))
    cell_tab = defaultdict(lambda: defaultdict(int))
    for r in queue:
        cell_tab[r["period"]][r["party"]] += 1
    lines = [
        "# LLM 분류 대기열 (여러 계정 분담)",
        "",
        f"- 만든 때: {datetime.now():%Y-%m-%d %H:%M}, 시드 {args.seed}, 묶음 크기 {args.block_size}",
        f"- 선거 구간 영상 {len(sample):,}개 중 이미 분류 {len(sample) - len(remain):,}개 제외 → 대기열 {len(queue):,}개, 묶음 {n_blocks}개",
        f"- 뺀 기준 파일: {', '.join(p.name for p in files) or '(없음)'}"
        + (f" (선거 구간 밖 id {len(unknown_done)}개는 무시)" if unknown_done else ""),
        f"- queue_sha {hashlib.sha256(ids_txt.encode()).hexdigest()[:12]}, done_sha {hashlib.sha256(done_txt.encode()).hexdigest()[:12]}",
        f"- prompt_sha {lc.load_prompt()[2][:8]} (모든 계정 같은 모델·effort·프롬프트)",
        "",
        "## 대기열의 구간 × 정당",
        "",
        "| 구간 | " + " | ".join(sorted({p for d in cell_tab.values() for p in d})) + " |",
    ]
    parties = sorted({p for d in cell_tab.values() for p in d})
    lines.append("|---" * (len(parties) + 1) + "|")
    for per in sorted(cell_tab):
        lines.append(f"| {per} | " + " | ".join(str(cell_tab[per].get(p, 0)) for p in parties) + " |")
    lines += [
        "",
        "## 실행",
        "",
        "계정마다 block_log.csv에서 아직 비어 있는 다음 묶음을 골라 이름을 적고 돌린다.",
        "",
        "```",
        "python -I scripts/llm_classify.py run --backend cli --set ids --ids data/llm_blocks/block_01.csv "
        "--allow-test --tag q01 --config-dir <그 계정의 설정 폴더>",
        "```",
        "",
        "- 같은 묶음을 두 계정이 돌리지 않는다. 멈추면 같은 계정·같은 명령으로 이어서 돈다",
        "- 테스트 80 영상도 대기열에 들어 있다(전체 분류는 평가가 끝난 뒤라 --allow-test)",
        "- 끝나면 block_log.csv에 끝난 시각과 ok·check_fail 수를 적는다",
    ]
    (out_dir / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"대기열 {len(queue):,}개 (이미 분류 {len(sample) - len(remain):,}개 제외), 묶음 {n_blocks}개 → data/llm_blocks/")


if __name__ == "__main__":
    main()
