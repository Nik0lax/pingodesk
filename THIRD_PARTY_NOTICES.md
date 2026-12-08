# Componentes de terceiros

O código do Pingo Desk está sob a licença do arquivo [LICENSE](LICENSE) (PolyForm Noncommercial 1.0.0).
O instalador do Pingo Desk também inclui os componentes abaixo, cada um com a sua própria licença,
que **não** é alterada pela licença do Pingo Desk.

## Qt 6 e Qt for Python (PySide6 / Shiboken6) — versão 6.12

- Copyright © The Qt Company Ltd. e outros colaboradores.
- Licença: **GNU Lesser General Public License v3.0** (LGPL-3.0), que complementa a GNU General
  Public License v3.0. Textos completos em [licenses/LGPL-3.0.txt](licenses/LGPL-3.0.txt) e
  [licenses/GPL-3.0.txt](licenses/GPL-3.0.txt).
- Código-fonte: <https://code.qt.io/> e <https://code.qt.io/cgit/pyside/pyside-setup.git/>.
- As bibliotecas do Qt são distribuídas sem modificações, como arquivos separados
  (`_internal\PySide6\*.dll` na pasta de instalação). Você pode substituí-las por outra versão
  compatível do Qt/PySide6, conforme permite a LGPL.

## Poppins

- Copyright © The Poppins Project Authors (Indian Type Foundry).
- Licença: **SIL Open Font License 1.1**. Texto incluído em
  `_internal/assets/fonts/poppins/OFL.txt`.
- [Código-fonte da fonte](https://github.com/itfoundry/Poppins).

## Python

- Copyright © Python Software Foundation.
- Licença: **PSF License Agreement**. Texto completo em [licenses/Python-PSF.txt](licenses/Python-PSF.txt).
- <https://www.python.org/>

## FFmpeg

- Copyright © os autores do FFmpeg.
- Licença: **LGPL 2.1 ou posterior** (compilado sem `--enable-gpl` e sem bibliotecas externas).
  Texto da LGPL em [licenses/LGPL-3.0.txt](licenses/LGPL-3.0.txt).
- O `ffmpeg.exe` distribuído é uma compilação mínima do FFmpeg 8.1.4, sem alterações no código,
  feita com o script `installer/build_ffmpeg.sh` deste repositório. Código-fonte:
  <https://ffmpeg.org/releases/ffmpeg-8.1.4.tar.xz>
- <https://ffmpeg.org/>

## yt-dlp

- Licença: **Unlicense** (domínio público).
- Vem embutido no instalador; o Pingo Desk baixa versões novas do release oficial
  (<https://github.com/yt-dlp/yt-dlp/releases>) conferindo o SHA-256 publicado.

## Empacotamento

O instalador é gerado com [PyInstaller](https://pyinstaller.org/) (GPL-2.0 com exceção que permite
distribuir programas empacotados sob outras licenças) e [Inno Setup](https://jrsoftware.org/isinfo.php).
Nenhum código desses dois programas é redistribuído além do carregador do PyInstaller, coberto
por essa exceção.
