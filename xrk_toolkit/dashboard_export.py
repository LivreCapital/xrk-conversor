"""
Exporta uma sessão carregada (Session) para o mesmo formato JSON usado pelo
dashboard HTML interativo (xrk-toolkit dashboard), permitindo carregar mais
de uma corrida nele.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .loader import Session
from .laps import best_lap, lap_times
from .track import reconstruct_lap_path

N_POINTS = 400  # pontos por volta após reamostragem


def _resample_uniform(x, arrs, n):
    x = np.asarray(x)
    new_x = np.linspace(x[0], x[-1], n)
    out = {}
    for k, a in arrs.items():
        out[k] = np.interp(new_x, x, a).tolist()
    return new_x.tolist(), out


def build_dashboard_data(session: Session) -> dict:
    """Constrói o dicionário no formato esperado pelo dashboard HTML."""
    lt = lap_times(session)
    b = best_lap(session)

    laps_full = {}
    for lap_num in range(1, session.lap_count + 1):
        g = session.df[session.df["Lap"] == lap_num].copy().reset_index(drop=True)
        g["RelTime"] = g["Time"] - g["Time"].min()
        t = g["RelTime"].to_numpy()
        speed = g["GPS Speed"].to_numpy()
        lat_g = g["GPS LatAcc"].to_numpy() if "GPS LatAcc" in g.columns else np.zeros_like(speed)

        dist = np.concatenate([[0.0], np.cumsum(0.5 * (speed[1:] + speed[:-1]) * np.diff(t))])

        path_df = reconstruct_lap_path(session, lap_num)
        X = path_df["X"].to_numpy()
        Y = path_df["Y"].to_numpy()

        n = min(len(t), len(X))
        t, speed, lat_g, dist, X, Y = t[:n], speed[:n], lat_g[:n], dist[:n], X[:n], Y[:n]

        new_t, resampled = _resample_uniform(t, {
            "speed": speed, "lat_g": lat_g, "dist": dist, "X": X, "Y": Y
        }, N_POINTS)

        dist_total = resampled["dist"][-1] or 1.0
        dist_frac = [d / dist_total for d in resampled["dist"]]

        laps_full[str(lap_num)] = {
            "t": [round(v, 3) for v in new_t],
            "speed": [round(v, 3) for v in resampled["speed"]],
            "lat_g": [round(v, 4) for v in resampled["lat_g"]],
            "dist": [round(v, 2) for v in resampled["dist"]],
            "dist_frac": [round(v, 5) for v in dist_frac],
            "X": [round(v, 2) for v in resampled["X"]],
            "Y": [round(v, 2) for v in resampled["Y"]],
            "lap_time": float(lt[lt["Lap"] == lap_num]["LapTime"].iloc[0]),
        }

    return {
        "meta": {
            "file": session.path.name,
            "track": session.track,
            "racer": session.racer,
            "datetime": str(session.datetime),
            "lap_count": session.lap_count,
        },
        "lap_times": lt.to_dict(orient="records"),
        "best_lap": int(b["Lap"]),
        "laps": laps_full,
    }


def export_json(session: Session, out_path: str | Path) -> None:
    data = build_dashboard_data(session)
    with open(out_path, "w") as f:
        json.dump(data, f)
