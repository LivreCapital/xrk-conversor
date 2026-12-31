"""
CLI da xrk-toolkit.

Comandos:
    info <arquivo.xrk>
        Mostra informações gerais da sessão (pista, nº de voltas, canais disponíveis).

    laps <arquivo.xrk> [--out tabela.csv]
        Lista tempo de cada volta e aponta a melhor volta.

    compare-laps <arquivo.xrk> <volta_a> <volta_b> [--channel "GPS Speed"] [--out grafico.png]
        Compara um canal entre duas voltas da mesma sessão.

    compare-sessions <arquivo1.xrk> <arquivo2.xrk> [...] [--channel "GPS Speed"]
                      [--out-csv resumo.csv] [--out-png grafico.png]
        Compara a melhor volta de várias sessões/pilotos entre si.

    track <arquivo.xrk> [--lap N] [--channel "GPS Speed"] [--out mapa.png]
        Gera o mapa reconstruído do traçado, colorido pelo canal escolhido.
        Se --lap não for informado, usa a melhor volta automaticamente.

    report <arquivo.xrk> [--out-dir pasta]
        Gera um relatório completo (tempos de volta, comparação da melhor volta
        vs 2ª melhor, e mapa da pista) numa pasta.

    export-json <arquivo.xrk> [--out sessao.json]
        Exporta a sessão no formato JSON usado pelo dashboard HTML interativo,
        permitindo carregar essa corrida lá (aba "Sessões" > Adicionar corrida).

    serve [--port 8722]
        Inicia um servidor local que o dashboard usa para converter arquivos
        .xrk automaticamente — deixe rodando e escolha o .xrk direto no
        dashboard, sem precisar rodar export-json manualmente.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import plots
from .dashboard_export import export_json
from .laps import best_lap, lap_times
from .loader import available_channels, load_session
from .sessions import load_many, session_summary


def cmd_info(args):
    s = load_session(args.file)
    print(f"Arquivo:   {s.path.name}")
    print(f"Pista:     {s.track or '(não informado)'}")
    print(f"Piloto:    {s.racer or '(não informado)'}")
    print(f"Veículo:   {s.vehicle or '(não informado)'}")
    print(f"Data:      {s.datetime}")
    print(f"Voltas:    {s.lap_count}")
    print(f"Canais com dados: {', '.join(available_channels(s))}")


def cmd_laps(args):
    s = load_session(args.file)
    lt = lap_times(s)
    b = best_lap(s)
    print(lt.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    print()
    print(f"Melhor volta: #{int(b['Lap'])} — {b['LapTime']:.3f}s")
    if args.out:
        lt.to_csv(args.out, index=False)
        print(f"\nTabela salva em {args.out}")


def cmd_compare_laps(args):
    s = load_session(args.file)
    out = args.out or f"compare_L{args.lap_a}_L{args.lap_b}.png"
    plots.plot_lap_comparison(s, args.lap_a, args.lap_b, out, channel=args.channel)
    print(f"Gráfico salvo em {out}")


def cmd_compare_sessions(args):
    sessions = load_many(args.files)
    df = session_summary(sessions)
    print(df.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    if args.out_csv:
        df.to_csv(args.out_csv, index=False)
        print(f"\nResumo salvo em {args.out_csv}")
    out_png = args.out_png or "compare_sessions.png"
    plots.plot_session_comparison(sessions, out_png, channel=args.channel)
    print(f"Gráfico salvo em {out_png}")


def cmd_track(args):
    s = load_session(args.file)
    lap_num = args.lap or int(best_lap(s)["Lap"])
    out = args.out or f"track_L{lap_num}.png"
    plots.plot_track_map(s, lap_num, out, color_channel=args.channel)
    print(f"Mapa salvo em {out} (volta {lap_num})")


def cmd_report(args):
    s = load_session(args.file)
    out_dir = Path(args.out_dir or f"report_{s.path.stem}")
    out_dir.mkdir(parents=True, exist_ok=True)

    lt = lap_times(s)
    lt.to_csv(out_dir / "tempos_de_volta.csv", index=False)
    plots.plot_lap_times(s, out_dir / "tempos_de_volta.png")

    b = best_lap(s)
    best_num = int(b["Lap"])
    first_lap, last_lap = int(lt["Lap"].min()), int(lt["Lap"].max())
    lt_sorted = lt[~lt["Lap"].isin({first_lap, last_lap})].sort_values("LapTime") if len(lt) > 2 else lt.sort_values("LapTime")
    second = lt_sorted.iloc[1]["Lap"] if len(lt_sorted) > 1 else best_num
    plots.plot_lap_comparison(s, best_num, int(second), out_dir / "melhor_vs_2a_melhor.png")

    plots.plot_track_map(s, best_num, out_dir / "mapa_pista.png")

    print(f"Relatório gerado em: {out_dir}/")
    print(" - tempos_de_volta.csv")
    print(" - tempos_de_volta.png")
    print(" - melhor_vs_2a_melhor.png")
    print(" - mapa_pista.png")


def cmd_export_json(args):
    s = load_session(args.file)
    out = args.out or f"{s.path.stem}.json"
    export_json(s, out)
    print(f"Sessão exportada para {out}")
    print("Carregue esse arquivo no dashboard (aba Sessões > Adicionar corrida).")


def cmd_serve(args):
    import os
    from .webapp import app
    os.environ.pop("PORT", None)  # force the safe 127.0.0.1 bind for local use
    print(f"xrk-toolkit: servidor local rodando em http://127.0.0.1:{args.port}")
    print("Deixe esta janela aberta enquanto usa o dashboard.")
    print("No dashboard, clique em 'Adicionar corrida' e escolha o .xrk direto.")
    print("Ctrl+C para parar.")
    app.run(host="127.0.0.1", port=args.port)


def build_parser():
    p = argparse.ArgumentParser(prog="xrk-toolkit", description="Análise de telemetria de kart (.xrk)")
    sub = p.add_subparsers(dest="command", required=True)

    p_info = sub.add_parser("info", help="Informações da sessão")
    p_info.add_argument("file")
    p_info.set_defaults(func=cmd_info)

    p_laps = sub.add_parser("laps", help="Tempos de volta")
    p_laps.add_argument("file")
    p_laps.add_argument("--out", help="Salvar tabela em CSV")
    p_laps.set_defaults(func=cmd_laps)

    p_cl = sub.add_parser("compare-laps", help="Compara duas voltas da mesma sessão")
    p_cl.add_argument("file")
    p_cl.add_argument("lap_a", type=int)
    p_cl.add_argument("lap_b", type=int)
    p_cl.add_argument("--channel", default="GPS Speed")
    p_cl.add_argument("--out")
    p_cl.set_defaults(func=cmd_compare_laps)

    p_cs = sub.add_parser("compare-sessions", help="Compara varias sessoes/pilotos")
    p_cs.add_argument("files", nargs="+")
    p_cs.add_argument("--channel", default="GPS Speed")
    p_cs.add_argument("--out-csv")
    p_cs.add_argument("--out-png")
    p_cs.set_defaults(func=cmd_compare_sessions)

    p_tr = sub.add_parser("track", help="Mapa reconstruido da pista")
    p_tr.add_argument("file")
    p_tr.add_argument("--lap", type=int, help="Numero da volta (padrao: melhor volta)")
    p_tr.add_argument("--channel", default="GPS Speed")
    p_tr.add_argument("--out")
    p_tr.set_defaults(func=cmd_track)

    p_rep = sub.add_parser("report", help="Relatorio completo em uma pasta")
    p_rep.add_argument("file")
    p_rep.add_argument("--out-dir")
    p_rep.set_defaults(func=cmd_report)

    p_exp = sub.add_parser("export-json", help="Exporta a sessao para o formato JSON do dashboard")
    p_exp.add_argument("file")
    p_exp.add_argument("--out")
    p_exp.set_defaults(func=cmd_export_json)

    p_srv = sub.add_parser("serve", help="Servidor local para conversao automatica de .xrk no dashboard")
    p_srv.add_argument("--port", type=int, default=8722)
    p_srv.set_defaults(func=cmd_serve)

    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
