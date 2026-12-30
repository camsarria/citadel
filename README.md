# Citadel

**Citadel** é um launcher de jogos local, livre e open source: junta numa única
página os jogos que já tem instalados — Steam, Heroic (Epic, GOG, Amazon),
Lutris, emuladores e entradas suas — e lança cada um pelo caminho certo.
Funciona com teclado e comando (setas + Enter), ao computador ou na TV.

*English summary below.*

- Sem contas, sem nuvem, sem telemetria. O servidor escuta só em `127.0.0.1`.
  (Os serviços de streaming abrem no seu browser, com a conta que lá tiver —
  ver [Streaming](#streaming).)
- Não lê o histórico do seu browser nem guarda palavras-passe ou sessões.
- Só usa a biblioteca padrão do Python 3.
- Interface em português (PT-PT) e inglês.

Estado: **0.2 — Linux (testado); Windows e macOS (não testados)**.

> **Aviso de plataformas: as versões para Windows e macOS existem, mas NÃO
> foram testadas.** A Citadel só foi usada e testada em Linux. O código e os
> builds para Windows e macOS foram escritos e verificados apenas com
> testes automáticos que *simulam* esses sistemas a partir de Linux, e
> compilados por CI — ninguém os experimentou ainda num PC Windows ou num
> Mac reais. Podem não detetar os seus jogos, não os lançar, ou nem
> arrancar. Se os experimentar, conte-nos o que aconteceu.

## Requisitos

| | |
|---|---|
| Obrigatório | Python ≥ 3.8 |
| Recomendado | `xdg-utils` (`xdg-open`) — lançar jogos do Heroic e abrir ligações web |
| Opcional | ImageMagick (`magick` ou `convert`) — capas reduzidas e convertidas para WebP. Sem ele a Citadel funciona, mas avisa que a arte fica limitada. **Na AppImage já vem incluído** (ver abaixo); na instalação por utilizador (`instalar.sh`), no Windows e no macOS é uma dependência externa opcional que tem de instalar à parte |
| Opcional | Steam, Heroic, Lutris, emuladores — usados se estiverem instalados |

Não há pacotes `pip` a instalar (ver `requirements.txt`).

## Instalar

### AppImage (Linux, sem instalar)

Descarregue `Citadel-x86_64.AppImage` da página
[Releases](../../releases) do projeto e:

```sh
chmod +x Citadel-x86_64.AppImage
./Citadel-x86_64.AppImage          # ou duplo clique no gestor de ficheiros
```

Arranca o servidor local e abre a interface no browser; o servidor fica a
correr enquanto a AppImage estiver aberta (`Ctrl+C` no terminal, ou terminar
o processo, para parar). Os dados ficam em `~/.local/share/citadel`, fora da
AppImage — os mesmos da instalação normal. Aceita as mesmas opções
(`--porta N`, `--dados DIR`, `--sem-browser`, `--versao`). Sem FUSE no
sistema: `./Citadel-x86_64.AppImage --appimage-extract-and-run`. Para
construir: `python -m PyInstaller --noconfirm --clean citadel.spec` e depois
`./construir-appimage.sh` (resultado em `dist/Citadel-x86_64.AppImage`).

**ImageMagick incluído na AppImage.** A AppImage traz o seu próprio
ImageMagick (em `usr/lib/magick/`, com as bibliotecas de que depende e o
seu próprio glibc/loader), por isso as capas são processadas mesmo num
Linux sem ImageMagick instalado; se o sistema tiver um, a AppImage usa na
mesma o seu. Isto é **só para a AppImage**: no **Windows e no macOS o
ImageMagick NÃO vem incluído** — continua a ser uma dependência externa
opcional (instale-o à parte, por exemplo do site oficial no Windows ou com
`brew install imagemagick` no macOS; sem ele a arte fica limitada). Ao
construir a AppImage, o `construir-appimage.sh` copia o ImageMagick do
sistema de build (`magick` ou `convert`, ou `MAGICK=/caminho/magick`); se não
houver nenhum, avisa claramente e a AppImage sai sem ele.

## Streaming

A secção **Streaming** tem três serviços: **Amazon Luna**, **GeForce NOW** e
**Xbox Cloud Gaming**. Escolher um abre o serviço **no seu browser
predefinido** (`xdg-open` no Linux, `open` no macOS, o abridor de URIs do
Windows) — exatamente como abrir a página à mão:

| Serviço | Abre |
|---|---|
| Amazon Luna | https://luna.amazon.com |
| GeForce NOW | https://play.geforcenow.com |
| Xbox Cloud Gaming | https://www.xbox.com/play |

- A conta de cada serviço é **a do seu browser**: se já tiver sessão iniciada
  lá, entra direto; se não, inicia sessão na página do serviço, como sempre.
- **A Citadel não faz login por si**, não vê nem guarda palavras-passe,
  sessões ou cookies, e não fala com estes serviços — só pede ao sistema para
  abrir o endereço.
- A lista é fixa: o servidor só abre estes três endereços (pedidos com
  outro serviço ou outro endereço são recusados).
- A Citadel não sabe que jogos tem em cada serviço nem se a sua subscrição
  está ativa; isso é tudo no site do serviço.

### Instalação por utilizador

```sh
./instalar.sh
```

Instala por utilizador (sem root) em `~/.local/share/citadel-app`, cria a
entrada **Citadel** no menu de aplicações e o comando `~/.local/bin/citadel`.
Pode correr-se de novo para atualizar. Para remover:

```sh
~/.local/share/citadel-app/desinstalar.sh            # mantém os seus dados
~/.local/share/citadel-app/desinstalar.sh --apagar-dados
```

Sem instalar, também se pode correr diretamente da pasta:

```sh
python3 -B citadel.py              # arranca o servidor e abre o browser
python3 -B citadel.py --servidor   # só o servidor, em primeiro plano
```

Opções: `--porta N`, `--dados DIR`, `--sem-browser`, `--versao`.

## Windows (não testado)

> **Não testado.** Ver o aviso no início desta página.

1. Descarregue o artefacto **`Citadel-Windows`** do build (GitHub Actions,
   ou da página de lançamentos quando existir) e extraia o `.zip` para uma
   pasta sua, por exemplo `%LOCALAPPDATA%\Programs\Citadel`.
2. Execute `Citadel.exe`. A Citadel arranca o servidor local em fundo e abre
   a interface no browser predefinido; não há janela própria.
3. Para criar um atalho, clique com o botão direito em `Citadel.exe` →
   *Mostrar mais opções* → *Criar atalho*.

O build **não é assinado**: o Windows SmartScreen mostra «O Windows protegeu
o seu PC». Para continuar: *Mais informações* → *Executar mesmo assim*. A
assinatura de código está fora do âmbito deste projeto, por agora.

Onde procura: Steam pelo registo (`HKCU\Software\Valve\Steam`) e em
`Program Files (x86)\Steam`; Heroic em `%APPDATA%\heroic`; jogos GOG pelo
registo (`HKLM\SOFTWARE\WOW6432Node\GOG.com\Games`, escrito pelo GOG
Galaxy e pelos instaladores da GOG). O Lutris não existe em Windows. Os
dados ficam em `%LOCALAPPDATA%\Citadel`. Para remover: apague a pasta do
programa (e, se quiser, a dos dados).

Construir a partir do código: `construir-windows.bat` (precisa de Python
≥ 3.8; usa o PyInstaller e deixa o resultado em `dist\Citadel\`).

## macOS (não testado)

> **Não testado.** Ver o aviso no início desta página.

1. Descarregue o artefacto **`Citadel-macOS`**, extraia-o e arraste a
   `Citadel.app` para *Aplicações*.
2. Abra a `Citadel.app`. A interface abre no browser predefinido.

O build **não é assinado nem notarizado**: o Gatekeeper diz que a app «não
pode ser aberta porque a Apple não consegue verificá-la». Para a abrir:
clique com o botão direito (ou Control+clique) na app → *Abrir* → *Abrir*;
em versões recentes do macOS pode ser preciso ir a *Definições do Sistema*
→ *Privacidade e segurança* → *Abrir mesmo assim*. A assinatura de código
está fora do âmbito deste projeto, por agora.

Onde procura: Steam em `~/Library/Application Support/Steam`; Heroic em
`~/Library/Application Support/heroic`; emuladores em `/Applications`
(RetroArch, Dolphin, PCSX2, DuckStation, PPSSPP) ou no Homebrew. O Lutris
não existe em macOS. Os dados ficam em
`~/Library/Application Support/Citadel`.

Construir a partir do código: `./construir-mac.sh` (resultado em
`dist/Citadel.app`).

## Builds (CI)

O workflow `.github/workflows/build.yml` corre em cada etiqueta `v*` (e à
mão, em *Actions → build → Run workflow*): em Ubuntu, Windows e macOS corre
a bateria de testes, compila com o PyInstaller (`citadel.spec`, uma pasta)
e publica os artefactos `Citadel-Linux`, `Citadel-Windows` e
`Citadel-macOS`; em Ubuntu gera também a AppImage (`construir-appimage.sh`),
artefacto `Citadel-AppImage`. Um build verde no CI quer dizer que os testes automáticos
passaram nesse sistema e que o executável foi gerado — **não** que alguém
o tenha experimentado com jogos reais.

Em Linux, a forma recomendada continua a ser `./instalar.sh`.

## Onde ficam os dados

Tudo o que é seu fica **fora** da pasta do programa, em
`$XDG_DATA_HOME/citadel` (normalmente `~/.local/share/citadel`) em Linux,
`%LOCALAPPDATA%\Citadel` em Windows e
`~/Library/Application Support/Citadel` em macOS, ou no diretório indicado
em `CITADEL_DATA_DIR` / `--dados`:

| Ficheiro | Conteúdo |
|---|---|
| `config.json` | Definições (gravadas pelo ecrã Definições) |
| `manual.json` | Jogos e ligações adicionados à mão |
| `recentes.json`, `favoritos.json` | Últimos lançamentos e favoritos |
| `cache/` | Capas e catálogo descarregados — pode apagar-se a qualquer momento |
| `citadel.log` | Registo do servidor |

## Como funciona

A Citadel é um pequeno servidor HTTP local (porta 8799 por omissão,
configurável) que serve a interface e uma API JSON. A cada pedido, a
biblioteca é recolhida das fontes:

- **Steam** — `appmanifest_*.acf` das bibliotecas Steam (incluindo as
  bibliotecas extra listadas em `libraryfolders.vdf`). Detetado nos layouts
  nativo, Flatpak (`com.valvesoftware.Steam`) e Snap. Capas da cache local
  do Steam ou da CDN da Steam.
- **Heroic** — `installed.json` do Legendary (Epic), GOG e Nile (Amazon),
  no pacote nativo e no Flatpak (`com.heroicgameslauncher.hgl`). Lança via
  `heroic://launch?appName=…&runner=…`.
- **Lutris** — `pga.db`, nativo e Flatpak (`net.lutris.Lutris`); jogos
  Battle.net são identificados pelo nome.
- **Emuladores** — RetroArch, Dolphin, PCSX2, DuckStation, PPSSPP e Eden
  são detetados automaticamente (binário no PATH ou Flatpak) e **só
  aparecem se estiverem instalados**. Pode acrescentar outros nas
  Definições com um comando que contenha `{rom}`. As ROMs são procuradas em
  `<pasta de jogos>/<plataforma>` (ex.: `~/Games/Retro`); a pasta de jogos é
  detetada (`~/Games`, `~/games`, `~/Jogos`, …) ou definida por si.
  Nota RetroArch: para um core específico, acrescente `-L /caminho/core.so`.
- **Entradas manuais** — um comando (executado tal como escrito, sem shell)
  ou uma ligação web (aberta no browser do sistema ou no que configurar).
- **Catálogo público (opcional)** — um URL `https://` para um ficheiro JSON
  `[{"title": "...", "url": "https://...", "platform": "...", "cover": "https://..."}]`.
  Vazio por omissão.

Tudo o que não for detetado pode ser configurado no ecrã **Definições**
(⚙): pastas adicionais do Steam e do Heroic, base de dados do Lutris,
pasta de jogos, emuladores, browser, idioma e porta. As Definições
mostram também o que foi detetado e onde.

### Segurança

- Escuta apenas em `127.0.0.1`; valida o cabeçalho `Host` (contra DNS
  rebinding) e exige pedidos JSON com origem local (contra CSRF).
- As entradas manuais executam comandos: quem tiver acesso à sua sessão
  local pode lançá-los. A Citadel é para o computador do próprio
  utilizador, não um serviço multiutilizador.

## Desenvolvimento

```sh
python3 -B -m unittest discover -s tests -v
```

Os testes correm num `HOME` temporário vazio (nunca tocam nos seus dados).
`tests/test_plataformas.py` testa as plataformas Windows e macOS com o
sistema **simulado** (registo, ambiente e lançamento de processos
falsificados) — prova a lógica, não o funcionamento num sistema real.
O teste da interface usa um Chromium headless se existir; o da conversão de
arte usa o ImageMagick se existir.

Estrutura:

```
citadel.py              ponto de entrada (lançador + servidor)
citadel/plataforma.py   ÚNICO módulo dependente do SO (Linux, Windows, macOS)
citadel/config.py       diretório de dados e definições
citadel/bibliotecas.py  Steam, Heroic, Lutris, emuladores, manuais, catálogo
citadel/arte.py         cache de capas (ImageMagick opcional)
citadel/catalogo.py     catálogo público opcional de ligações
citadel/dados.py        manuais, recentes, favoritos
citadel/i18n.py         traduções; textos em citadel/idiomas/*.json
citadel/servidor.py     servidor HTTP e API
web/                    interface (HTML/CSS/JS, sem dependências)
citadel.spec            PyInstaller (Windows, macOS, Linux)
construir-windows.bat   build Windows · construir-mac.sh  build macOS
.github/workflows/      CI: testes + builds nos três sistemas
```

Para traduzir para outro idioma, copie `citadel/idiomas/en.json` para
`<código>.json`, traduza os valores e acrescente o código a `IDIOMAS` em
`citadel/config.py`.

## Licença

Copyright © os autores da Citadel.

Este programa é software livre: pode redistribuí-lo e/ou modificá-lo nos
termos da **GNU General Public License**, tal como publicada pela Free
Software Foundation, na versão 3 da Licença ou (à sua escolha) qualquer
versão posterior. É distribuído na esperança de ser útil, mas **sem
qualquer garantia**. Ver [`LICENSE`](LICENSE).

As capas de jogos mostradas pertencem aos respetivos titulares; a Citadel
não as distribui — são obtidas em runtime e guardadas apenas na cache local.

---

## English summary

Citadel is a free (GPL-3.0-or-later), local game launcher. It gathers your
installed Steam, Heroic (Epic/GOG/Amazon), Lutris and emulator games — native
and Flatpak layouts — plus your own manual entries into one keyboard/gamepad
friendly web page served on `127.0.0.1`, and launches each one the right way.
No accounts, no cloud, no telemetry, no browser-history reading, Python
standard library only. On Linux, the quickest way is the AppImage: download
`Citadel-x86_64.AppImage` from the Releases page, `chmod +x
Citadel-x86_64.AppImage` and run it (or double-click it) — it starts the
local server and opens your browser, no installation needed, with data kept
outside the AppImage. Or install with `./instalar.sh` (per user, no root),
remove with `desinstalar.sh`. User data lives in `~/.local/share/citadel`
(or `$CITADEL_DATA_DIR`). Switch the interface to English in Settings (⚙).
User data lives in `%LOCALAPPDATA%\Citadel` on Windows and in
`~/Library/Application Support/Citadel` on macOS.

**Platform warning: Windows and macOS versions exist but are UNTESTED.**
Citadel has only been used and tested on Linux. The Windows and macOS code
and builds (`Citadel-Windows`, `Citadel-macOS` artifacts from GitHub
Actions) have only been checked by automated tests that *simulate* those
systems from Linux, and built by CI — nobody has run them on a real Windows
PC or Mac yet. They may fail to detect or launch your games, or fail to
start at all. The builds are **unsigned**: Windows SmartScreen ("More info
→ Run anyway") and macOS Gatekeeper (right-click → Open) will show
warnings; code signing is out of scope for now.

Streaming: Amazon Luna, GeForce NOW and Xbox Cloud Gaming open in your
default browser (fixed list of URLs; anything else is rejected). Each
service uses the account already signed in on that browser — Citadel never
signs in for you and stores no credentials. ImageMagick: **bundled inside
the AppImage** (covers are processed even on a Linux without ImageMagick);
on Windows and macOS — and with `instalar.sh` — it is **not** bundled and
remains an optional external dependency.
