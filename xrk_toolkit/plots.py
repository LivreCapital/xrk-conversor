"""
Geração de gráficos matplotlib para as análises: tempos de volta, comparação
de canais entre voltas/sessões e mapa da pista colorido por canal.
"""
from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from .laps import compare_laps, lap_times
from .loader import Session
from .sessions import best_lap_channel_comparison, session_summary
from .track import reconstruct_lap_path


def plot_lap_times(session: Session, out_path: str | Path) -> None:
    lt = lap_times(session)
    fig, ax = plt.subplots(figsize=(9, 5))
    ax.bar(lt["Lap"], lt["LapTime"], color="#2b6cb0")
    ax.set_xlabel("Volta")
    ax.set_ylabel("Tempo (s)")
    ax.set_title(f"Tempos de volta — {session.label}")
    ax.grid(axis="y", alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_lap_comparison(session: Session, lap_a: int, lap_b: int, out_path: str | Path,
                         channel: str = "GPS Speed") -> None:
    cmp = compare_laps(session, lap_a, lap_b, channel)
    cols = [c for c in cmp.columns if c != "RelTime"]
    fig, ax = plt.subplots(figsize=(10, 5))
    for c in cols:
        ax.plot(cmp["RelTime"], cmp[c], label=c)
    ax.set_xlabel("Tempo na volta (s)")
    ax.set_ylabel(channel)
    ax.set_title(f"{channel}: volta {lap_a} vs volta {lap_b} — {session.label}")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_session_comparison(sessions: list[Session], out_path: str | Path,
                             channel: str = "GPS Speed") -> None:
    cmp = best_lap_channel_comparison(sessions, channel)
    cols = [c for c in cmp.columns if c != "RelTime"]
    fig, ax = plt.subplots(figsize=(10, 5))
    for c in cols:
        ax.plot(cmp["RelTime"], cmp[c], label=c)
    ax.set_xlabel("Tempo na volta (s)")
    ax.set_ylabel(channel)
    ax.set_title(f"Comparação entre sessões (melhor volta) — {channel}")
    ax.legend()
    ax.grid(alpha=0.3)
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def plot_track_map(session: Session, lap_num: int, out_path: str | Path,
                    color_channel: str = "GPS Speed") -> None:
    path_df = reconstruct_lap_path(session, lap_num)
    fig, ax = plt.subplots(figsize=(8, 8))
    sc = ax.scatter(path_df["X"], path_df["Y"], c=path_df[color_channel], cmap="viridis", s=6)
    ax.plot(path_df["X"].iloc[0], path_df["Y"].iloc[0], "r^", markersize=12, label="Largada/Chegada")
    cbar = fig.colorbar(sc, ax=ax)
    cbar.set_label(color_channel)
    ax.set_aspect("equal")
    ax.set_title(f"Traçado reconstruído — volta {lap_num} — {session.label}")
    ax.legend()
    fig.tight_layout()
    fig.savefig(out_path, dpi=150)
    plt.close(fig)


def save_session_summary_csv(sessions: list[Session], out_path: str | Path) -> pd.DataFrame:
    df = session_summary(sessions)
    df.to_csv(out_path, index=False)
    return df
