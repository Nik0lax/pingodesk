"""Baixa um vídeo de rede social (Instagram, TikTok, X, Facebook, Threads...).

Roda num processo separado do dock: o yt-dlp é grande e só fica na memória
enquanto um download acontece. O dock lê o andamento por linhas JSON na saída
padrão:

    {"event": "title", "title": "..."}
    {"event": "progress", "percent": 41.5, "speed": 1234567, "eta": 12}
    {"event": "done", "path": "C:/.../video.mp4"}
    {"event": "error", "message": "..."}

Uso: python video_download.py URL PASTA QUALIDADE
     PingoDesk.exe --video-download URL PASTA QUALIDADE   (versão instalada)
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

_VENV_SITE = Path(__file__).resolve().parent / ".venv" / "Lib" / "site-packages"
if _VENV_SITE.is_dir() and str(_VENV_SITE) not in sys.path:
    sys.path.append(str(_VENV_SITE))  # prévia de desenvolvimento (python do sistema + .venv)

QUALITIES = ("best", "1080", "720", "480", "audio")
BROWSER_AGENT = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                 "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def emit(event: str, **data) -> None:
    print(json.dumps({"event": event, **data}, ensure_ascii=False), flush=True)


def attach_stdout() -> None:
    """No executável sem console (PyInstaller --windowed) sys.stdout é None,
    mesmo com o dock lendo a saída por um pipe: reabre o handle herdado."""
    if sys.stdout is not None:
        return
    import ctypes
    import msvcrt
    handle = ctypes.windll.kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
    if handle in (0, -1, None):
        sys.stdout = open(os.devnull, "w")
        return
    descriptor = msvcrt.open_osfhandle(handle, os.O_WRONLY)
    sys.stdout = os.fdopen(descriptor, "w", encoding="utf-8", buffering=1)


def ffmpeg_path() -> str | None:
    """Só o ffmpeg que vem com o Pingo Desk (compilado pelo installer/build_ffmpeg.sh):
    o download não depende de nada instalado no PC."""
    here = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
    for candidate in (here / "ffmpeg.exe", here / "installer" / "ffmpeg.exe"):
        if candidate.is_file():
            return str(candidate)
    return None


# ---- yt-dlp sempre atual ----------------------------------------------------
# Os sites mudam toda semana; a versão embutida no instalador envelhece. O
# pacote Python oficial do yt-dlp (release "yt-dlp", um zip importável) é
# baixado do GitHub, conferido pelo SHA-256 publicado no mesmo release e usado
# no lugar do embutido. Se algo falhar, o embutido continua valendo.
RELEASES = "https://github.com/yt-dlp/yt-dlp/releases/latest/download/"
UPDATE_EVERY = 3 * 24 * 3600
TOOLS = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "PingoDesk" / "tools"
UPDATED_ZIP = TOOLS / "yt-dlp.zip"
UPDATE_STATE = TOOLS / "yt-dlp.json"


def fetch(url: str, timeout: float) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "PingoDesk"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read()


def zip_version(path: Path) -> str:
    import zipfile
    try:
        with zipfile.ZipFile(path) as archive:
            text = archive.read("yt_dlp/version.py").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""
    found = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", text)
    return found.group(1) if found else ""


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in re.findall(r"\d+", version))


def update_ytdlp(force: bool = False) -> bool:
    """Baixa o yt-dlp mais novo se a última conferência for antiga (ou se force).
    Devolve True quando instalou uma versão nova."""
    import hashlib
    try:
        state = json.loads(UPDATE_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    if not force and time.time() - float(state.get("checked", 0)) < UPDATE_EVERY:
        return False
    try:
        sums = fetch(RELEASES + "SHA2-256SUMS", 8).decode("utf-8", "replace")
        expected = next((line.split()[0].lower() for line in sums.splitlines()
                         if line.strip().endswith(" yt-dlp") or line.strip().endswith("*yt-dlp")), "")
        TOOLS.mkdir(parents=True, exist_ok=True)
        if not expected or expected == state.get("sha256"):
            state["checked"] = time.time()
            UPDATE_STATE.write_text(json.dumps(state), encoding="utf-8")
            return False
        data = fetch(RELEASES + "yt-dlp", 60)
        if hashlib.sha256(data).hexdigest().lower() != expected:
            return False  # arquivo corrompido ou adulterado: mantém o atual
        partial = UPDATED_ZIP.with_suffix(".part")
        partial.write_bytes(data)
        if not zip_version(partial):
            partial.unlink(missing_ok=True)
            return False
        os.replace(partial, UPDATED_ZIP)
        UPDATE_STATE.write_text(json.dumps({"checked": time.time(), "sha256": expected,
                                            "version": zip_version(UPDATED_ZIP)}), encoding="utf-8")
        return True
    except (OSError, ValueError):
        return False  # sem internet ou GitHub fora: tenta de novo na próxima vez


def load_ytdlp():
    """Usa o yt-dlp atualizado quando ele é mais novo que o embutido e importa sem erro."""
    bundled = ""
    try:
        from importlib.metadata import version as package_version
        bundled = package_version("yt-dlp")
    except Exception:  # noqa: BLE001 - no executável não há metadados do pacote
        pass
    updated = zip_version(UPDATED_ZIP) if UPDATED_ZIP.is_file() else ""
    if updated and (not bundled or version_key(updated) >= version_key(bundled)):
        sys.path.insert(0, str(UPDATED_ZIP))
        try:
            import yt_dlp
            return yt_dlp
        except Exception:  # noqa: BLE001 - versão nova incompatível: volta ao embutido
            sys.path.remove(str(UPDATED_ZIP))
            for name in [name for name in sys.modules if name == "yt_dlp" or name.startswith("yt_dlp.")]:
                del sys.modules[name]
    import yt_dlp
    return yt_dlp


def format_for(quality: str, merge: bool) -> str:
    if quality == "audio":
        return "ba[ext=m4a]/ba/b"
    limit = f"[height<={quality}]" if quality.isdigit() else ""
    if merge:
        # H.264 + AAC primeiro: o MP4 resultante abre em qualquer player do Windows.
        return f"bv*[vcodec^=avc1]{limit}+ba[ext=m4a]/bv*{limit}+ba/b{limit}/bv*+ba/b"
    # Sem ffmpeg não dá para juntar vídeo e áudio separados: só arquivos completos.
    return f"b{limit}[ext=mp4]/b{limit}/b[ext=mp4]/b"


def friendly_error(message: str) -> str:
    text = re.sub(r"\x1b\[[0-9;]*m", "", str(message)).replace("ERROR: ", "").strip()
    lower = text.casefold()
    if "unsupported url" in lower:
        return "Este link não é de um site suportado."
    if "login" in lower or "cookies" in lower or "private" in lower or "rate-limit" in lower:
        return "O site pediu login para liberar este vídeo. Ele pode ser privado ou restrito."
    if "no video" in lower or "there is no video" in lower:
        return "Não há vídeo neste link."
    if "unable to download webpage" in lower or "getaddrinfo" in lower or "timed out" in lower:
        return "Não foi possível acessar o site. Verifique a conexão."
    if "http error 404" in lower:
        return "O vídeo não foi encontrado. Ele pode ter sido apagado."
    return text.splitlines()[0][:220] if text else "O download falhou."


def glob_escape(text: str) -> str:
    return re.sub(r"([\[\]*?])", r"[\1]", text)


def unique_path(folder: Path, name: str, extension: str) -> Path:
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")[:120] or "video"
    path = folder / f"{name}.{extension}"
    counter = 2
    while path.exists():
        path = folder / f"{name} ({counter}).{extension}"
        counter += 1
    return path


# ---- Threads: o yt-dlp ainda não reconhece; o vídeo vem do HTML público ----
def is_threads(url: str) -> bool:
    host = urllib.parse.urlparse(url).netloc.casefold()
    return host.endswith("threads.net") or host.endswith("threads.com")


def threads_video(url: str) -> tuple[str, str]:
    request = urllib.request.Request(url, headers={"User-Agent": BROWSER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"})
    with urllib.request.urlopen(request, timeout=20) as response:
        page = response.read().decode("utf-8", "replace")
    found = re.search(r'"video_versions"\s*:\s*\[\s*\{[^\]]*?"url"\s*:\s*"([^"]+)"', page)
    if found:
        video = json.loads(f'"{found.group(1)}"')
    else:
        meta = re.search(r'<meta[^>]+property="og:video(?::secure_url)?"[^>]+content="([^"]+)"', page)
        if not meta:
            raise RuntimeError("Não há vídeo neste link do Threads, ou ele não é público.")
        video = html.unescape(meta.group(1))
    title = re.search(r'<meta[^>]+property="og:title"[^>]+content="([^"]+)"', page)
    return video, html.unescape(title.group(1)) if title else "Vídeo do Threads"


def download_direct(url: str, target: Path) -> None:
    request = urllib.request.Request(url, headers={"User-Agent": BROWSER_AGENT})
    partial = target.with_name(target.name + ".part")
    with urllib.request.urlopen(request, timeout=30) as response, open(partial, "wb") as output:
        total = int(response.headers.get("Content-Length") or 0)
        done, started, last = 0, time.monotonic(), 0.0
        while chunk := response.read(256 * 1024):
            output.write(chunk)
            done += len(chunk)
            now = time.monotonic()
            if now - last > 0.25 and total:
                speed = done / max(now - started, 0.001)
                emit("progress", percent=done * 100 / total, speed=speed, eta=(total - done) / max(speed, 1))
                last = now
    os.replace(partial, target)


def run_threads(url: str, folder: Path) -> None:
    video, title = threads_video(url)
    emit("title", title=title)
    target = unique_path(folder, title, "mp4")
    download_direct(video, target)
    emit("done", path=str(target))


# ---- demais sites: yt-dlp -------------------------------------------------
class QuietLogger:
    def debug(self, _message):
        pass

    def info(self, _message):
        pass

    def warning(self, _message):
        pass

    def error(self, _message):
        pass


def run_ytdlp(url: str, folder: Path, quality: str) -> None:
    update_ytdlp()
    yt_dlp = load_ytdlp()

    ffmpeg = ffmpeg_path()
    state = {"title_sent": False, "path": None}

    def progress(status):
        info = status.get("info_dict") or {}
        if not state["title_sent"] and info.get("title"):
            emit("title", title=info["title"])
            state["title_sent"] = True
        if status.get("status") == "downloading":
            total = status.get("total_bytes") or status.get("total_bytes_estimate") or 0
            done = status.get("downloaded_bytes") or 0
            percent = done * 100 / total if total else None
            emit("progress", percent=percent, speed=status.get("speed"), eta=status.get("eta"))
        elif status.get("status") == "finished":
            state["path"] = status.get("filename")

    def postprocessed(status):
        if status.get("status") == "finished":
            path = (status.get("info_dict") or {}).get("filepath")
            if path:
                state["path"] = path

    options = {
        "format": format_for(quality, ffmpeg is not None),
        "outtmpl": str(folder / "%(title).110B [%(id)s].%(ext)s"),
        "noplaylist": True,
        "restrictfilenames": False,
        "windowsfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "logger": QuietLogger(),
        "progress_hooks": [progress],
        "postprocessor_hooks": [postprocessed],
        "concurrent_fragment_downloads": 4,
        "retries": 3,
    }
    if ffmpeg:
        options["ffmpeg_location"] = ffmpeg
        if quality != "audio":
            options["merge_output_format"] = "mp4"
    with yt_dlp.YoutubeDL(options) as downloader:
        info = downloader.extract_info(url, download=True)
        if info and info.get("_type") == "playlist":
            entries = [entry for entry in info.get("entries") or [] if entry]
            info = entries[0] if entries else info
        path = state["path"] or (info or {}).get("filepath") or (info or {}).get("_filename")
        if not path and info:
            path = downloader.prepare_filename(info)
        if (not path or not Path(path).exists()) and info and info.get("id"):
            # Depois de juntar vídeo e áudio, o arquivo final tem outra extensão.
            matches = sorted(folder.glob(f"*[[]{glob_escape(info['id'])}[]].*"),
                             key=lambda item: item.stat().st_mtime, reverse=True)
            matches = [item for item in matches if not item.name.endswith((".part", ".ytdl"))]
            if matches:
                path = str(matches[0])
    emit("done", path=str(path or folder))


def main(arguments: list[str]) -> int:
    attach_stdout()
    if len(arguments) < 3:
        emit("error", message="Parâmetros inválidos.")
        return 2
    url, folder, quality = arguments[0].strip(), Path(arguments[1]), arguments[2]
    if quality not in QUALITIES:
        quality = "best"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        if is_threads(url):
            run_threads(url, folder)
        else:
            run_ytdlp(url, folder, quality)
    except Exception as error:  # noqa: BLE001 - qualquer falha vira mensagem para o usuário
        message = friendly_error(str(error))
        # O site pode ter mudado: busca um yt-dlp novo e tenta mais uma vez, num
        # processo limpo (o módulo antigo já está carregado neste).
        if (not is_threads(url) and not os.environ.get("PINGO_DOWNLOAD_RETRY")
                and not re.search(r"login|private|privad|cookies", str(error), re.I)
                and update_ytdlp(force=True)):
            command = [sys.executable] + ([] if getattr(sys, "frozen", False) else [str(Path(__file__).resolve())])
            if getattr(sys, "frozen", False):
                command.append("--video-download")
            import subprocess
            sys.stdout.flush()
            return subprocess.call(command + arguments, env={**os.environ, "PINGO_DOWNLOAD_RETRY": "1"},
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        emit("error", message=message)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
