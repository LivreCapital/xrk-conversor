"""
Reconstrução do traçado da pista quando não há canal de Latitude/Longitude
(caso comum quando o logger só grava GPS Speed/Heading, como neste dataset).

Integra velocidade + heading no tempo (dead reckoning) para gerar um mapa X/Y
aproximado da pista. Como a pista é um circuito fechado, aplicamos uma
correção de "fechamento de volta" (loop closure) distribuindo o erro
acumulado ao longo dos pontos, o que deixa o traçado visualmente fiel mesmo
sem coordenadas GPS reais.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .laps import lap_channel
from .loader import Session


def reconstruct_lap_path(session: Session, lap_num: int) -> pd.DataFrame:
    """Retorna DataFrame com colunas X, Y (metros, origem arbitrária) para uma volta,
    além de Time e, quando disponíveis, GPS Speed / GPS LatAcc pra colorir o mapa.
    """
    g = session.df[session.df["Lap"] == lap_num].copy().reset_index(drop=True)
    if "GPS Speed" not in g.columns or "GPS Heading" not in g.columns:
        raise ValueError("Sessão não tem canais GPS Speed e/ou GPS Heading necessários.")

    g["RelTime"] = g["Time"] - g["Time"].min()
    dt = g["RelTime"].diff().fillna(0.0).to_numpy()
    speed = g["GPS Speed"].to_numpy()  # m/s
    heading_rad = np.deg2rad(g["GPS Heading"].to_numpy())

    dx = speed * np.sin(heading_rad) * dt
    dy = speed * np.cos(heading_rad) * dt

    x = np.cumsum(dx)
    y = np.cumsum(dy)

    # Correção de fechamento de volta: como a pista é um circuito, o ponto
    # final deveria coincidir com o inicial. Distribui o erro linearmente.
    n = len(x)
    if n > 1:
        err_x = x[-1] - x[0]
        err_y = y[-1] - y[0]
        correction = np.linspace(0, 1, n)
        x = x - correction * err_x
        y = y - correction * err_y

    g["X"] = x
    g["Y"] = y
    return g


def track_bounds(path_df: pd.DataFrame) -> tuple[float, float, float, float]:
    """Retorna (xmin, xmax, ymin, ymax) com margem de 5%."""
    xmin, xmax = path_df["X"].min(), path_df["X"].max()
    ymin, ymax = path_df["Y"].min(), path_df["Y"].max()
    mx = (xmax - xmin) * 0.05 or 1
    my = (ymax - ymin) * 0.05 or 1
    return xmin - mx, xmax + mx, ymin - my, ymax + my
