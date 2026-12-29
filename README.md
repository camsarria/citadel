# Citadel

**Citadel** é um launcher de jogos local, livre e open source: junta numa única
página os jogos que já tem instalados — Steam, Heroic (Epic, GOG, Amazon),
Lutris, emuladores e entradas suas — e lança cada um pelo caminho certo.
Funciona com teclado e comando (setas + Enter), ao computador ou na TV.

*English summary below.*

- Sem contas, sem nuvem, sem telemetria. O servidor escuta só em `127.0.0.1`.
- Não lê o histórico do seu browser nem guarda palavras-passe ou sessões.
- Só usa a biblioteca padrão do Python 3.
- Interface em português (PT-PT) e inglês.

Estado: **0.1 — núcleo para Linux**.

> **Aviso de plataformas: a Citadel só foi testada em Linux.** Não existem
> versões para Windows nem para macOS, e nenhum código foi testado nesses
> sistemas. O suporte a Windows e os serviços de streaming (Amazon Luna,
> GeForce NOW, Xbox Cloud Gaming) estão planeados para versões seguintes;
> na interface, o streaming aparece como «em breve».

## Requisitos

| | |
|---|---|
| Obrigatório | Python ≥ 3.8 |
| Recomendado | `xdg-utils` (`xdg-open`) — lançar jogos do Heroic e abrir ligações web |
| Opcional | ImageMagick (`magick` ou `convert`) — capas reduzidas e convertidas para WebP. Sem ele a Citadel funciona, mas avisa que a arte fica limitada |
| Opcional | Steam, Heroic, Lutris, emuladores — usados se estiverem instalados |

Não há pacotes `pip` a instalar (ver `requirements.txt`).

## Instalar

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

## Onde ficam os dados

Tudo o que é seu fica **fora** da pasta do programa, em
`$XDG_DATA_HOME/citadel` (normalmente `~/.local/share/citadel`), ou no
diretório indicado em `CITADEL_DATA_DIR` / `--dados`:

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
O teste da interface usa um Chromium headless se existir; o da conversão de
arte usa o ImageMagick se existir.

Estrutura:

```
citadel.py              ponto de entrada (lançador + servidor)
citadel/plataforma.py   ÚNICO módulo dependente do SO (Linux agora; Windows a seguir)
citadel/config.py       diretório de dados e definições
citadel/bibliotecas.py  Steam, Heroic, Lutris, emuladores, manuais, catálogo
citadel/arte.py         cache de capas (ImageMagick opcional)
citadel/catalogo.py     catálogo público opcional de ligações
citadel/dados.py        manuais, recentes, favoritos
citadel/i18n.py         traduções; textos em citadel/idiomas/*.json
citadel/servidor.py     servidor HTTP e API
web/                    interface (HTML/CSS/JS, sem dependências)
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
standard library only. Install with `./instalar.sh` (per user, no root),
remove with `desinstalar.sh`. User data lives in `~/.local/share/citadel`
(or `$CITADEL_DATA_DIR`). Switch the interface to English in Settings (⚙).
Platform note: Citadel has only been tested on Linux; there are no
Windows or macOS builds, and no code has been tested on those systems.
Windows support and streaming services are planned for later versions.
