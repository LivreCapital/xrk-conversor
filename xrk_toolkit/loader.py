"""
Carregamento de arquivos .xrk (AiM) e conversão para pandas DataFrame.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import pandas as pd
import pyxrk


@dataclass
class Session:
    """Representa uma sessão de telemetria carregada de um arquivo .xrk."""

    path: Path
    track: str
    racer: str
    vehicle: str
    datetime: object
    lap_count: int
    df: pd.DataFrame
    channel_names: list = field(default_factory=list)

    @property
    def label(self) -> str:
        """Rótulo curto pra usar em gráficos/tabelas."""
        base = self.racer.strip() or self.path.stem
        dt = str(self.datetime).split(".")[0] if self.datetime else ""
        return f"{base} ({dt})" if dt else base


def load_session(path: str | Path) -> Session:
    """Carrega um arquivo .xrk e retorna uma Session com DataFrame de todas as voltas."""
    path = Path(path)
    run = pyxrk.Run.load(str(path))
    table = run.to_table()
    df = table.to_pandas()

    return Session(
        path=path,
        track=run.track or "",
        racer=run.racer or "",
        vehicle=run.vehicle or "",
        datetime=run.datetime,
        lap_count=run.lap_count,
        df=df,
        channel_names=list(run.channel_names),
    )


def available_channels(session: Session) -> list[str]:
    """Retorna apenas os canais que de fato têm dados no DataFrame carregado."""
    ignore = {"Lap", "Time"}
    return [c for c in session.df.columns if c not in ignore]
