"""Gera o instalador do Pingo Desk: dist\\PingoDesk-Setup-<versão>.exe

Uso (na pasta do projeto):
    .venv\\Scripts\\python.exe installer\\build.py [--update-source PASTA_OU_URL]

--update-source: onde os PCs vão procurar versões novas (ex.: \\\\servidor\\TI\\PingoDesk).
Fica gravado no instalador; para publicar uma versão, copie o Setup e o
latest.json gerados em dist\\ para essa pasta.

Etapas: ícone → PyInstaller (PingoDesk.exe com Python e Qt embutidos) → remoção
do que o dock não usa → Inno Setup (Setup.exe) → latest.json.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# A versão vem do dock.py (APP_VERSION): app e instalador nunca divergem.
VERSION = re.search(r'^APP_VERSION = "([^"]+)"', (ROOT / "dock.py").read_text(encoding="utf-8"),
                    re.M).group(1)
INSTALLER = ROOT / "installer"
BUILD = ROOT / "build"
APP = BUILD / "dist" / "PingoDesk"
ICON = INSTALLER / "pingodesk.ico"
FONTS = ROOT / "assets" / "fonts" / "poppins"

# Partes do Qt/Python que entram de carona mas o dock não usa (~60 MB).
UNUSED = [
    "PySide6/opengl32sw.dll",            # OpenGL por software (o dock não usa OpenGL)
    "PySide6/translations",              # janelas de arquivo são as nativas do Windows
    "PySide6/Qt6Pdf.dll", "PySide6/Qt6OpenGL.dll", "PySide6/Qt6VirtualKeyboard.dll",
    "PySide6/Qt6Quick.dll", "PySide6/Qt6Qml.dll", "PySide6/Qt6QmlMeta.dll",
    "PySide6/Qt6QmlModels.dll", "PySide6/Qt6QmlWorkerScript.dll",
    "PySide6/plugins/generic", "PySide6/plugins/networkinformation",
    "PySide6/plugins/platforminputcontexts", "PySide6/plugins/tls", "PySide6/plugins/styles",
    "PySide6/plugins/platforms/qdirect2d.dll", "PySide6/plugins/platforms/qminimal.dll",
    "PySide6/plugins/platforms/qoffscreen.dll",
    "PySide6/plugins/imageformats/qpdf.dll", "PySide6/plugins/imageformats/qgif.dll",
    "PySide6/plugins/imageformats/qicns.dll", "PySide6/plugins/imageformats/qtga.dll",
    "PySide6/plugins/imageformats/qtiff.dll", "PySide6/plugins/imageformats/qwbmp.dll",
    "PySide6/plugins/imageformats/qwebp.dll",
    # ssl, hashlib, bz2 e lzma ficam: o download de vídeos (yt-dlp) usa https.
]


def run(*cmd) -> None:
    print(">", " ".join(str(c) for c in cmd), flush=True)
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def find_iscc() -> Path:
    candidates = [
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles", "")) / "Inno Setup 6" / "ISCC.exe",
        Path(os.environ.get("ProgramFiles(x86)", "")) / "Inno Setup 6" / "ISCC.exe",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    sys.exit("Inno Setup 6 não encontrado. Instale com:  winget install JRSoftware.InnoSetup --scope user")


PUBLISHER = "Pingo"
PRODUCT = "Pingo Desk"


def version_tuple() -> tuple[int, int, int, int]:
    parts = [int(part) for part in re.findall(r"\d+", VERSION)[:4]]
    return tuple(parts + [0] * (4 - len(parts)))  # type: ignore[return-value]


def write_version_file(destination: Path) -> Path:
    """Metadados do PingoDesk.exe (Detalhes do arquivo e Gerenciador de Tarefas,
    que mostra a FileDescription como nome do processo)."""
    numbers = version_tuple()
    strings = {
        "CompanyName": PUBLISHER,
        "FileDescription": PRODUCT,
        "FileVersion": VERSION,
        "InternalName": "PingoDesk",
        "LegalCopyright": f"© {PUBLISHER}",
        "OriginalFilename": "PingoDesk.exe",
        "ProductName": PRODUCT,
        "ProductVersion": VERSION,
    }
    entries = ",\n".join(f"          StringStruct({key!r}, {value!r})" for key, value in strings.items())
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(f"""# Gerado pelo installer/build.py a partir de APP_VERSION.
VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('041604B0', [
{entries}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
""", encoding="utf-8")
    return destination


def write_guard_resource(destination: Path) -> Path:
    """Ícone e descrição do auxiliar que devolve a barra do Windows se o dock sair."""
    numbers = ",".join(str(number) for number in version_tuple())
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ICON, destination.with_name(ICON.name))  # caminho relativo: o rc não lida bem com espaços
    destination.write_text(f"""1 ICON "{ICON.name}"
1 VERSIONINFO
FILEVERSION {numbers}
PRODUCTVERSION {numbers}
FILEOS 0x40004
FILETYPE 0x1
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "041604B0"
    BEGIN
      VALUE "CompanyName", "{PUBLISHER}"
      VALUE "FileDescription", "{PRODUCT} - controle da barra de tarefas"
      VALUE "FileVersion", "{VERSION}"
      VALUE "OriginalFilename", "PingoDeskTaskbar.exe"
      VALUE "ProductName", "{PRODUCT}"
      VALUE "ProductVersion", "{VERSION}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x0416, 1200
  END
END
""", encoding="utf-8")
    return destination


def build_taskbar_guard(destination: Path) -> None:
    zig = os.environ.get("PINGODOCK_ZIG") or shutil.which("zig")
    if not zig:
        sys.exit("Zig não encontrado. Inclua zig.exe no PATH ou defina PINGODOCK_ZIG.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    resource = write_guard_resource(destination.with_name("taskbar_guard.rc"))
    run(zig, "cc", "-target", "x86_64-windows-gnu", "-std=c11", "-Os", "-s",
        "-municode", "-Wl,--subsystem,windows", INSTALLER / "taskbar_guard.c", resource, "-o", destination)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    py = sys.executable
    guard = BUILD / "native" / "PingoDeskTaskbar.exe"
    build_taskbar_guard(guard)
    run(py, INSTALLER / "make_icon.py", ICON)
    version_file = write_version_file(BUILD / "version_info.txt")

    run(py, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed",
        "--name", "PingoDesk", "--icon", ICON, "--version-file", version_file,
        "--add-data", f"{FONTS}:assets/fonts/poppins",
        "--add-data", f"{ROOT / 'assets' / 'wallpapers'}:assets/wallpapers",
        "--distpath", BUILD / "dist", "--workpath", BUILD / "work", "--specpath", BUILD,
        "--exclude-module", "tkinter", "--exclude-module", "unittest",
        "--exclude-module", "pydoc", "--exclude-module", "xmlrpc",
        # Download de vídeos: roda o próprio PingoDesk.exe com --video-download.
        "--hidden-import", "video_download", "--collect-submodules", "yt_dlp",
        ROOT / "dock.py")

    internal = APP / "_internal"
    shutil.copy2(guard, APP / guard.name)
    # ffmpeg mínimo (só junta vídeo e áudio) para o download de vídeos funcionar
    # sem nada instalado no PC. Gerado pelo installer/build_ffmpeg.sh.
    ffmpeg = INSTALLER / "ffmpeg.exe"
    if not ffmpeg.is_file():
        sys.exit("falta installer/ffmpeg.exe: gere com installer/build_ffmpeg.sh (veja o cabeçalho do script)")
    shutil.copy2(ffmpeg, APP / "ffmpeg.exe")
    before = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file())
    for rel in UNUSED:
        target = internal / rel
        if target.is_dir():
            shutil.rmtree(target)
        elif target.exists():
            target.unlink()
    # O Windows 10/11 já fornece ICU e UCRT compatíveis com as APIs do sistema.
    # Cópias coletadas de outros programas podem ocultar as DLLs corretas.
    for pattern in ("api-ms-win-*.dll", "ucrtbase.dll", "icuuc.dll", "icudt*.dll"):
        for dll in internal.glob(pattern):
            dll.unlink()
    after = sum(f.stat().st_size for f in APP.rglob("*") if f.is_file())
    print(f"pacote: {before / 2**20:.0f} MB → {after / 2**20:.0f} MB")

    # Licenças: a do Pingo Desk e as dos componentes de terceiros (exigidas pela LGPL/PSF).
    shutil.copy2(ROOT / "LICENSE", APP / "LICENSE.txt")
    shutil.copy2(ROOT / "THIRD_PARTY_NOTICES.md", APP / "THIRD_PARTY_NOTICES.md")
    shutil.copytree(ROOT / "licenses", APP / "licenses", dirs_exist_ok=True)

    # Pasta/URL de atualizações gravada ao lado do PingoDesk.exe (o dock lê dali).
    baked = APP / "update_source.txt"
    if "--update-source" in sys.argv:
        source = sys.argv[sys.argv.index("--update-source") + 1]
        baked.write_text(source, encoding="utf-8")
        print(f"atualizações em: {source}")

    if "--no-setup" in sys.argv:
        return
    run(find_iscc(), f"/DAppVersion={VERSION}", INSTALLER / "pingodesk.iss")
    setup_name = f"PingoDesk-Setup-{VERSION}.exe"
    # Manifesto que os docks instalados leem para saber se há versão nova.
    (ROOT / "dist" / "latest.json").write_text(
        json.dumps({"version": VERSION, "setup": setup_name}, indent=2), encoding="utf-8")
    print(f"\nInstalador pronto: {ROOT / 'dist' / setup_name}")
    print("Para publicar: copie o Setup e o latest.json de dist\\ para a pasta de atualizações.")


if __name__ == "__main__":
    main()
