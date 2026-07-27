# Publicando o conversor online (pra usar de qualquer lugar, inclusive celular)

Isso transforma o conversor de `.xrk` num serviço de internet de verdade —
depois de publicado, o dashboard (em qualquer computador ou celular) consegue
converter arquivos sem precisar de nada rodando na sua máquina.

Vou usar o **Render** como exemplo porque tem plano gratuito e o site inteiro
é configurável clicando, sem precisar digitar comando nenhum. Leva uns 10-15
minutos na primeira vez.

## Passo 1 — Colocar o código no GitHub

O Render publica a partir de um repositório do GitHub. Se você nunca usou:

1. Crie uma conta em https://github.com (gratuito)
2. Clique no `+` no canto superior direito → **New repository**
3. Dê um nome (ex: `xrk-toolkit`), deixe como **Public** ou **Private** (tanto faz), não marque nenhuma opção extra, clique **Create repository**
4. Na página do repositório vazio, clique no link **uploading an existing file**
5. Arraste a pasta `xrk_toolkit` inteira (ou os arquivos de dentro dela) pra essa área — o GitHub aceita arrastar e soltar, não precisa de terminal
6. Role pra baixo e clique **Commit changes**

## Passo 2 — Criar o serviço no Render

1. Crie uma conta em https://render.com (dá pra entrar direto com a conta do GitHub)
2. No painel, clique **New +** → **Web Service**
3. Conecte sua conta do GitHub e escolha o repositório que você criou no passo 1
4. Preencha:
   - **Name**: qualquer nome (ex: `xrk-conversor`)
   - **Language/Environment**: Python 3
   - **Build Command**: `pip install -r requirements-web.txt`
   - **Start Command**: `gunicorn xrk_toolkit.webapp:app --timeout 120`
   - **Instance Type**: Free
5. Clique **Create Web Service**

O Render vai instalar tudo e iniciar o serviço sozinho. Isso demora alguns
minutos na primeira vez. Quando terminar, a página mostra uma URL parecida
com:

```
https://xrk-conversor.onrender.com
```

Essa é a URL que você vai colar no dashboard (painel "Sessões" → campo
"Conversor" → Salvar).

## Passo 3 — Testar

Abra `https://SEU-SERVICO.onrender.com/ping` direto no navegador — se
aparecer `{"ok": true}`, está no ar. Agora cole essa mesma URL (sem o
`/ping` no final) no dashboard e tente adicionar um `.xrk`.

## Sobre o plano gratuito

O plano free do Render "dorme" depois de alguns minutos sem uso — a primeira
conversão depois de um tempo parado pode demorar uns 30-50 segundos pra
"acordar" o serviço (as próximas são rápidas). Se isso incomodar, o Render
tem planos pagos que ficam sempre ativos, mas o gratuito já resolve o
essencial: usar de qualquer lugar sem depender do seu computador.

## Sobre o dashboard em si

Esse guia publica só o **conversor** (o back-end que lê o `.xrk`). O
`dashboard_telemetria.html` continua sendo um arquivo que você abre
localmente ou hospeda separadamente (por exemplo, subindo ele também pro
GitHub Pages, Netlify, ou qualquer hospedagem de site estático — é só um
arquivo HTML). Uma vez publicado, abrir esse link no celular já funciona
como uma espécie de "app" — não tem necessidade de programar um aplicativo
nativo separado pra isso.
