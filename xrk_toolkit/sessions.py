"""
Comparação entre múltiplas sessões (arquivos .xrk diferentes = pilotos/dias/baterias distintas).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .laps import best_lap, lap_times
from .loader import Session, load_session


def load_many(paths: list[str | Path]) -> list[Session]:
    return [load_session(p) for p in paths]


def session_summary(sessions: list[Session]) -> pd.DataFrame:
    """Tabela resumo: 1 linha por sessão com melhor volta, média, nº de voltas."""
    rows = []
    for s in sessions:
        lt = lap_times(s)
        b = best_lap(s)
        first_lap, last_lap = int(lt["Lap"].min()), int(lt["Lap"].max())
        valid_lt = lt[~lt["Lap"].isin({first_lap, last_lap})]
        rows.append(
            {
                "Sessao": s.label,
                "Arquivo": s.path.name,
                "Pista": s.track,
                "Voltas": s.lap_count,
                "MelhorVolta": b["LapTime"],
                "MelhorVolta_Num": int(b["Lap"]),
                "MediaVoltas_s": valid_lt["LapTime"].mean() if len(valid_lt) > 0 else lt["LapTime"].mean(),
                "VelMax_ms": lt["MaxSpeed_ms"].max() if "MaxSpeed_ms" in lt.columns else None,
            }
        )
    df = pd.DataFrame(rows).sort_values("MelhorVolta").reset_index(drop=True)
    return df


def best_lap_channel_comparison(sessions: list[Session], channel: str = "GPS Speed") -> pd.DataFrame:
    """Compara o canal escolhido na melhor volta de cada sessão, alinhado por tempo relativo."""
    from .laps import lap_channel  # local import pra evitar ciclo

    series = {}
    for s in sessions:
        b = best_lap(s)
        lap_num = int(b["Lap"])
        g = lap_channel(s, lap_num, channel).set_index("RelTime")[[channel]]
        g = g.rename(columns={channel: s.label})
        series[s.label] = g

    combined = None
    for _, g in series.items():
        combined = g if combined is None else combined.join(g, how="outer")
    combined = combined.sort_index().interpolate(method="index")
    return combined.reset_index()
