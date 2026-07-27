# xrk-toolkit

Ferramenta em Python para ler e analisar arquivos `.xrk` (telemetria AiM —
MyChron/SmartyCam etc., comum em kart). Usa a biblioteca `pyxrk` por baixo
dos panos e adiciona análise de voltas, comparação entre pilotos/sessões e
reconstrução do mapa da pista.

## Instalação

Requer Python 3.9+.

```bash
cd xrk_toolkit
pip install -e .
```

Isso instala o comando `xrk-toolkit` no seu terminal.

## Uso rápido

```bash
# Informações gerais do arquivo (pista, piloto, voltas, canais disponíveis)
xrk-toolkit info sessao.xrk

# Tabela com tempo de cada volta + melhor volta
xrk-toolkit laps sessao.xrk --out tempos.csv

# Compara um canal (padrão: velocidade GPS) entre duas voltas da mesma sessão
xrk-toolkit compare-laps sessao.xrk 12 15 --out grafico.png

# Compara a melhor volta de várias sessões/pilotos entre si
xrk-toolkit compare-sessions piloto1.xrk piloto2.xrk piloto3.xrk --out-csv resumo.csv --out-png comparacao.png

# Mapa reconstruído do traçado, colorido por velocidade (ou outro canal)
xrk-toolkit track sessao.xrk --lap 12 --channel "GPS Speed" --out mapa.png

# Relatório completo (CSV de tempos + 3 gráficos) numa pasta
xrk-toolkit report sessao.xrk --out-dir relatorio_sessao

# Exporta a sessão pro formato JSON do dashboard interativo (pra carregar
# outras corridas na aba "Sessões" do dashboard)
xrk-toolkit export-json sessao.xrk --out sessao.json

# Sobe um conversor local — o dashboard manda o .xrk direto pra ele e recebe
# o resultado na hora, sem passo manual (deixe essa janela aberta)
xrk-toolkit serve
```

Quer usar o dashboard de qualquer lugar (ou do celular), sem depender do seu
computador? Veja `DEPLOY.md` — publica esse mesmo conversor na internet em
uns 15 minutos, sem usar terminal.

## Sobre canais faltando (ex: sem Acelerômetro/RPM)

Alguns loggers/configurações só gravam os canais de GPS (velocidade,
aceleração lateral/longitudinal, heading, altitude etc.), sem
acelerômetro, giroscópio, RPM ou velocidade de roda. O toolkit lida com
isso automaticamente — `info` mostra só os canais que realmente têm dados
na sessão carregada, e o resto do toolkit ignora os canais vazios.

## Mapa da pista sem coordenadas GPS

Muitos arquivos `.xrk` de kart não trazem latitude/longitude explícitas,
só velocidade e heading (rumo). Para gerar o mapa, o módulo `track.py`
integra velocidade × heading ao longo do tempo (dead reckoning) e aplica
uma correção de "fechamento de volta" — já que a pista é um circuito
fechado, o ponto final da volta é forçado a coincidir com o inicial,
distribuindo o erro acumulado ao longo da volta. O resultado é um mapa
aproximado, bom o suficiente pra visualizar o traçado e colorir por
velocidade/aceleração — não é uma medição GPS de precisão.

## Usando como biblioteca Python

```python
from xrk_toolkit import load_session, lap_times, best_lap, reconstruct_lap_path

s = load_session("sessao.xrk")
print(lap_times(s))
print(best_lap(s))

path = reconstruct_lap_path(s, lap_num=12)  # DataFrame com colunas X, Y, GPS Speed...
```

## Estrutura do projeto

```
xrk_toolkit/
  loader.py    -> carrega o .xrk e converte pra DataFrame (Session)
  laps.py      -> tempos de volta, melhor volta, comparação entre voltas
  sessions.py  -> comparação entre múltiplos arquivos/pilotos
  track.py     -> reconstrução do mapa da pista (dead reckoning)
  plots.py     -> geração dos gráficos (matplotlib)
  cli.py       -> interface de linha de comando
```

## Próximos passos sugeridos

- Detecção automática de setores (splits) dentro da volta
- Exportar relatório em PDF/HTML único
- Suporte a canais adicionais quando o logger gravar acelerômetro/RPM
  (o código já ignora canais vazios automaticamente, então isso deve
  funcionar sem alterações quando você tiver um arquivo com mais sensores)
