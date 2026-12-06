"""Backup das configurações do Pingo Desk: exportar, importar e restaurar padrões.

O arquivo exportado é um JSON com a configuração, a agenda e as notas. Antes de
qualquer importação ou restauração, os arquivos atuais são copiados para
<pasta de dados>/backups/<data-hora>/, e só então são substituídos (escrita
atômica), para que um arquivo inválido nunca deixe o dock sem configuração.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

BACKUP_APP = "PingoDesk"
# Backups feitos antes da troca de nome (Pingo Dock) continuam válidos.
ACCEPTED_APPS = (BACKUP_APP, "PingoDock")
BACKUP_FORMAT = 1
KEPT_SNAPSHOTS = 10


class BackupError(Exception):
    """Arquivo de backup ilegível ou com estrutura inválida (mensagem para o usuário)."""


@dataclass(frozen=True)
class DataFiles:
    config: Path
    agenda: Path
    notes: Path

    def existing(self) -> list[Path]:
        return [path for path in (self.config, self.agenda, self.notes) if path.exists()]


@dataclass(frozen=True)
class Bundle:
    config: dict[str, Any]
    agenda: list[dict[str, Any]] | None
    notes: dict[str, Any] | None
    version: str


def read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return None


def write_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(temporary, path)


def export_bundle(destination: Path, files: DataFiles, version: str) -> None:
    config = read_json(files.config)
    agenda = read_json(files.agenda)
    notes = read_json(files.notes)
    write_atomic(destination, {
        "app": BACKUP_APP,
        "format": BACKUP_FORMAT,
        "version": version,
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "config": config if isinstance(config, dict) else {},
        "agenda": agenda if isinstance(agenda, list) else [],
        "notes": notes if isinstance(notes, dict) else {},
    })


def matches_default(value: Any, default: Any) -> bool:
    if isinstance(default, bool):
        return isinstance(value, bool)
    if isinstance(default, (int, float)):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, str):
        return isinstance(value, str)
    if isinstance(default, list):
        return isinstance(value, list)
    if isinstance(default, dict):
        return isinstance(value, dict)
    return True


def validate_config(data: Any, defaults: dict[str, Any]) -> dict[str, Any]:
    """Confere os tipos das opções conhecidas e a lista de apps. Opções que o
    dock grava fora dos padrões (papel de parede, Central de Controle...) são
    mantidas como vieram."""
    if not isinstance(data, dict):
        raise BackupError("O arquivo não contém configurações do Pingo Desk.")
    wrong = sorted(key for key, default in defaults.items()
                   if key in data and not matches_default(data[key], default))
    if wrong:
        raise BackupError("Opções com valor inválido: " + ", ".join(wrong) + ".")
    apps = data.get("apps", [])
    if not all(isinstance(app, dict) and isinstance(app.get("path", ""), str) for app in apps):
        raise BackupError("A lista de apps do arquivo está corrompida.")
    return dict(data)


def read_bundle(source: Path, defaults: dict[str, Any]) -> Bundle:
    try:
        content = json.loads(source.read_text(encoding="utf-8"))
    except OSError as error:
        raise BackupError(f"Não foi possível ler o arquivo: {error.strerror or error}.") from error
    except ValueError as error:
        raise BackupError("O arquivo não é um JSON válido.") from error
    if not isinstance(content, dict) or content.get("app") not in ACCEPTED_APPS:
        raise BackupError("Este arquivo não é um backup do Pingo Desk.")
    if not isinstance(content.get("format"), int) or content["format"] > BACKUP_FORMAT:
        raise BackupError("O backup foi feito por uma versão mais nova do Pingo Desk.")
    agenda = content.get("agenda")
    if agenda is not None and not (isinstance(agenda, list) and all(isinstance(item, dict) for item in agenda)):
        raise BackupError("A agenda do arquivo está corrompida.")
    notes = content.get("notes")
    if notes is not None and not isinstance(notes, dict):
        raise BackupError("As notas do arquivo estão corrompidas.")
    return Bundle(validate_config(content.get("config"), defaults), agenda, notes,
                  str(content.get("version", "")))


def snapshot(files: DataFiles, backups: Path) -> Path | None:
    """Copia os arquivos atuais para uma pasta datada; mantém as 10 mais recentes."""
    present = files.existing()
    if not present:
        return None
    target = backups / time.strftime("%Y%m%d-%H%M%S")
    suffix = 1
    while target.exists():
        target = backups / f"{time.strftime('%Y%m%d-%H%M%S')}-{suffix}"
        suffix += 1
    target.mkdir(parents=True)
    for path in present:
        shutil.copy2(path, target / path.name)
    for old in sorted((entry for entry in backups.iterdir() if entry.is_dir()), reverse=True)[KEPT_SNAPSHOTS:]:
        shutil.rmtree(old, ignore_errors=True)
    return target


def apply_bundle(bundle: Bundle, files: DataFiles, backups: Path) -> Path | None:
    saved = snapshot(files, backups)
    config = dict(bundle.config)
    config["welcome_seen"] = True
    write_atomic(files.config, config)
    if bundle.agenda is not None:
        write_atomic(files.agenda, bundle.agenda)
    if bundle.notes is not None:
        write_atomic(files.notes, bundle.notes)
    return saved


def reset_config(files: DataFiles, backups: Path) -> Path | None:
    """Padrões de fábrica das preferências. Agenda e notas são dados do usuário
    e continuam; a cópia em backups/ permite desfazer."""
    saved = snapshot(files, backups)
    try:
        files.config.unlink()
    except FileNotFoundError:
        pass
    return saved
