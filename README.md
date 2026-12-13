# SyncScope

Sincronização de pastas e discos com o Google Drive para Linux, no estilo do Insync. Distribuído como AppImage.

Visual no padrão **Breeze do KDE Plasma 6** (claro/escuro automático, cor de destaque do sistema e animações do Kirigami). Prints em [`docs/prints`](docs/prints).

Desenvolvido por **Samuel Gomes**.

## Recursos

- Login com a conta do Google pelo navegador (várias contas, Meu Drive ou Drive compartilhado)
- Qualquer pasta **ou disco/partição inteira** (inclusive pendrives e HDs externos) ligada a qualquer pasta do Drive
- Cinco modos: **Bidirecional**, **Somente enviar**, **Somente baixar**, **Espelho para o Drive**, **Espelho do Drive**
- Sincroniza assim que algo muda na pasta (inotify) e verifica o Drive em intervalos
- Conflitos: as duas versões são mantidas
- Trava de segurança contra exclusões em massa; itens apagados vão para a lixeira
- Exclusões por padrão (`*.tmp`, `node_modules/`, …) para cada pasta
- Histórico de atividade, notificações
- Fica minimizado na bandeja do sistema (fechar/minimizar manda para a bandeja; clique no ícone abre)
- Opção de iniciar junto com o sistema (em Configurações ou no menu da bandeja), já minimizado
- Limite de banda de envio/download e número de transferências em paralelo
- Aba Diagnóstico: detecta a distro (Debian/Ubuntu/Mint, Fedora, Arch, openSUSE) e instala o que falta

## Download

[`releases/SyncScope-1.3.0-x86_64.AppImage`](releases/SyncScope-1.3.0-x86_64.AppImage) — novidades em [`releases/NOTAS-1.3.0.md`](releases/NOTAS-1.3.0.md).

A partir da 1.3.0 o próprio app avisa e instala as versões novas.

## Uso

```bash
chmod +x SyncScope-1.3.0-x86_64.AppImage
./SyncScope-1.3.0-x86_64.AppImage
```

Sem FUSE 2: `./SyncScope-1.3.0-x86_64.AppImage --appimage-extract-and-run`

## Como funciona

O motor de sincronização é o [rclone](https://rclone.org) (MIT), embutido no AppImage. O SyncScope
usa o embutido ou o do sistema, o que for mais novo, e adapta os comandos à versão
(recuperação automática e resolução de conflitos exigem a 1.66 ou mais nova).

Arquivos:

- `~/.config/syncscope/config.json`: pastas e preferências
- `~/.config/syncscope/rclone.conf`: autorização do Google (permissão 600)
- `~/.local/share/syncscope/`: histórico, estado do bisync e lixeira local

## Rodar a partir do código

```bash
pip install PySide6
python3 -m syncscope        # dentro de src/
```

## Gerar o AppImage

```bash
packaging/build_appimage.sh
```

O script precisa de: Python portátil (python-build-standalone) em `PYSRC`, binário do rclone
em `RCLONE_BIN`, runtime AppImage tipo 2 em `RUNTIME`, além de `mksquashfs` e `rsync`.

## Licença

Interface: Qt / PySide6 (LGPL). Motor: rclone (MIT).

## Publicar uma versão nova (para o atualizador do app)

1. Mude `APP_VERSION` em `src/syncscope/config.py` e gere o AppImage.
2. Publique de um destes jeitos (o app usa a versão mais nova que encontrar):
   - **Release do GitHub** com tag `vX.Y.Z` e o `.AppImage` anexado; ou
   - copie o AppImage para `releases/` e atualize `releases/latest.json` (`version`, `url`, `sha256`, `size`).
