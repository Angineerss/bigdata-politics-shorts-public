"""정당별 '정당·후보 유튜브 숏츠 일별 게시량' 그래프 (output/volume/fig_volume_daily.png의 정당별 버전).

실행: python -I scripts/plot_volume_by_party.py   (팀프로젝트 폴더에서, matplotlib 필요)
입력: data/shorts_all.csv (date = KST 게시일, actor_type = party/candidate)
출력
  - output/volume/fig_volume_daily_by_party.png      : 5개 정당을 위아래로 모은 그림 (정당마다 y축 범위 다름)
  - output/volume/fig_volume_daily_<정당>.png       : 정당별 단독 그림
  - output/volume/volume_daily_by_party.csv          : 날짜 × 정당 × 채널종류 개수 (0인 날 포함)
기간: 2021-07-01 ~ 수집일. 2021-07 이전 날짜 영상(예전 영상이 쇼츠로 분류된 것)은 제외.
음영: 선거일 D-60 ~ D+0, 점선 = 선거일 (전체 그림과 같은 기준)
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "output" / "volume"
plt.rcParams["font.family"] = "Malgun Gothic"
plt.rcParams["axes.unicode_minus"] = False

PARTIES = ["더불어민주당", "국민의힘", "조국혁신당", "개혁신당", "정의당"]
ELECTIONS = [("20대 대선", "2022-03-09"), ("8회 지선", "2022-06-01"), ("22대 총선", "2024-04-10"),
             ("21대 대선", "2025-06-03"), ("9회 지선", "2026-06-03")]
COLORS = {"party": "#4472C4", "candidate": "#F0A030"}
START = "2021-07-01"


def daily_table(df: pd.DataFrame) -> pd.DataFrame:
    days = pd.date_range(START, df["date"].max(), freq="D")
    t = (df.groupby(["party", "date", "actor_type"]).size().unstack("actor_type", fill_value=0)
         .reindex(columns=["party", "candidate"], fill_value=0))
    idx = pd.MultiIndex.from_product([PARTIES, days], names=["party", "date"])
    return t.reindex(idx, fill_value=0)


def draw(ax, d: pd.DataFrame, party: str, cand_names: str, show_labels: bool = True) -> None:
    x = d.index
    ax.bar(x, d["party"], width=1.0, color=COLORS["party"], label=f"정당 채널 (총 {d['party'].sum():,})")
    if d["candidate"].sum():
        ax.bar(x, d["candidate"], width=1.0, bottom=d["party"], color=COLORS["candidate"],
               label=f"후보 개인 채널: {cand_names} (총 {d['candidate'].sum():,})")
    ymax = (d["party"] + d["candidate"]).max()
    ax.set_ylim(0, ymax * 1.18 + 1)
    for name, day in ELECTIONS:
        e = pd.Timestamp(day)
        ax.axvspan(e - pd.Timedelta(days=60), e, color="0.85", alpha=0.6, zorder=0)
        ax.axvline(e, color="black", ls="--", lw=0.9)
        if show_labels:
            ax.text(e, ax.get_ylim()[1] * 0.97, f"{name}\n{day}", ha="right", va="top", fontsize=7.5)
    ax.set_ylabel("숏츠 수 (개)")
    ax.legend(loc="lower right", bbox_to_anchor=(1, 1), ncol=2, fontsize=9, frameon=False)
    ax.xaxis.set_major_locator(mdates.MonthLocator(bymonth=[1, 7]))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    ax.set_xlim(pd.Timestamp(START) - pd.Timedelta(days=10), x.max() + pd.Timedelta(days=10))


def main() -> None:
    df = pd.read_csv(ROOT / "data" / "shorts_all.csv", encoding="utf-8-sig", dtype={"id": str})
    df["date"] = pd.to_datetime(df["date"])
    df = df[df["date"] >= START]
    cands = df[df["actor_type"] == "candidate"].groupby("party")["actor_name"].unique()
    cand_label = {p: "·".join(cands.get(p, [])) for p in PARTIES}
    tab = daily_table(df)
    end = df["date"].max().strftime("%Y-%m")
    OUT.mkdir(exist_ok=True)
    tab.rename(columns={"party": "party_channel", "candidate": "candidate_channel"}).reset_index().assign(date=lambda t: t["date"].dt.strftime("%Y-%m-%d")).to_csv(
        OUT / "volume_daily_by_party.csv", index=False, encoding="utf-8-sig")

    # 모음 그림
    fig, axes = plt.subplots(len(PARTIES), 1, figsize=(18, 3.2 * len(PARTIES)), sharex=True)
    for i, (ax, p) in enumerate(zip(axes, PARTIES)):
        draw(ax, tab.loc[p], p, cand_label[p], show_labels=(i == 0))
        ax.set_title(p, loc="left", fontsize=12, fontweight="bold")
    fig.suptitle(f"정당별 정당·후보 유튜브 숏츠 일별 게시량 (2021-07 ~ {end}, 선거 D-60~D+0 음영, 정당마다 y축 범위 다름)",
                 fontsize=14)
    fig.tight_layout()
    fig.savefig(OUT / "fig_volume_daily_by_party.png", dpi=150)
    plt.close(fig)

    # 정당별 단독 그림
    for p in PARTIES:
        fig, ax = plt.subplots(figsize=(18, 6))
        draw(ax, tab.loc[p], p, cand_label[p])
        ax.set_title(f"{p} 정당·후보 유튜브 숏츠 일별 게시량 (2021-07 ~ {end}, 선거 D-60~D+0 음영)", fontsize=13, loc="left")
        fig.tight_layout()
        fig.savefig(OUT / f"fig_volume_daily_{p}.png", dpi=150)
        plt.close(fig)

    s = tab.groupby(level="party").sum().reindex(PARTIES)
    s["합계"] = s.sum(axis=1)
    print(s.to_string())
    print("→ output/volume/fig_volume_daily_by_party.png, fig_volume_daily_<정당>.png, volume_daily_by_party.csv")


if __name__ == "__main__":
    main()
