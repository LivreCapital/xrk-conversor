"""
Análise de voltas: tempos, melhor volta, comparação de canais entre voltas.
"""
from __future__ import annotations

import pandas as pd

from .loader import Session


def lap_times(session: Session) -> pd.DataFrame:
    """Retorna DataFrame com tempo de cada volta (s) e velocidade média/máxima."""
    rows = []
    for lap_num, g in session.df.groupby("Lap"):
        t = g["Time"].max() - g["Time"].min()
        row = {"Lap": int(lap_num), "LapTime": t, "Samples": len(g)}
        if "GPS Speed" in g.columns:
            row["AvgSpeed_ms"] = g["GPS Speed"].mean()
            row["MaxSpeed_ms"] = g["GPS Speed"].max()
        rows.append(row)
    out = pd.DataFrame(rows).sort_values("Lap").reset_index(drop=True)
    return out


def best_lap(session: Session, exclude_first: bool = True, exclude_last: bool = True) -> pd.Series:
    """Retorna a linha (Lap, LapTime, ...) da melhor volta.

    exclude_first: ignora a volta 1 por padrão, já que costuma ser volta de saída
    (sai dos boxes, não é volta cronometrada "limpa").
    exclude_last: ignora a última volta por padrão, pelo mesmo motivo (costuma ser
    volta de entrada nos boxes, parcial — sem isso ela podia "vencer" por ser mais
    curta em distância, não por ser mais rápida de verdade).
    """
    lt = lap_times(session)
    candidates = lt
    if exclude_first and len(lt) > 1:
        candidates = candidates[candidates["Lap"] != lt["Lap"].min()]
    if exclude_last and len(candidates) > 1:
        candidates = candidates[candidates["Lap"] != lt["Lap"].max()]
    if candidates.empty:
        candidates = lt
    return candidates.loc[candidates["LapTime"].idxmin()]


def lap_channel(session: Session, lap_num: int, channel: str) -> pd.DataFrame:
    """Retorna Time x canal para uma volta específica, com tempo relativo ao início da volta."""
    g = session.df[session.df["Lap"] == lap_num][["Time", channel]].copy()
    g["RelTime"] = g["Time"] - g["Time"].min()
    return g.reset_index(drop=True)


def compare_laps(session: Session, lap_a: int, lap_b: int, channel: str = "GPS Speed") -> pd.DataFrame:
    """Compara um canal entre duas voltas da mesma sessão, alinhado por tempo relativo.

    Usa interpolação simples pra alinhar os dois em uma base de tempo comum.
    """
    a = lap_channel(session, lap_a, channel).rename(columns={channel: f"{channel}_L{lap_a}"})
    b = lap_channel(session, lap_b, channel).rename(columns={channel: f"{channel}_L{lap_b}"})

    a = a.set_index("RelTime")[[f"{channel}_L{lap_a}"]]
    b = b.set_index("RelTime")[[f"{channel}_L{lap_b}"]]

    combined = a.join(b, how="outer").sort_index()
    combined = combined.interpolate(method="index").dropna()
    return combined.reset_index()
