"""Zarządzanie konfiguracją, profilami zadań i rozpoznawaniem dysku USB po pliku-znaczniku."""

from __future__ import annotations

import datetime
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from kopiaplus.models import BackupProfile, ConflictMode
from kopiaplus.utils import list_available_drives

CONFIG_FILENAME = "kopiaplus_config.json"
MARKER_FILENAME = ".kopiaplus_marker.json"


def get_app_data_dir() -> Path:
    """
    Zwraca katalog na konfigurację i raporty.
    W trybie portable używa katalogu aplikacji; jeśli jest tylko do odczytu,
    bezpiecznie przełącza się na folder domowy użytkownika (~/.kopiaplus).
    """
    if getattr(sys, "frozen", False):
        candidate = Path(sys.executable).resolve().parent
    else:
        candidate = Path(__file__).resolve().parent.parent

    try:
        probe = candidate / ".kopiaplus_write_test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return candidate
    except OSError:
        fallback = Path.home() / ".kopiaplus"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def profile_to_dict(profile: BackupProfile) -> Dict[str, Any]:
    return {
        "name": profile.name,
        "source_dir": profile.source_dir,
        "dest_dir": profile.dest_dir,
        "conflict_mode": profile.conflict_mode.value,
        "ignore_system_files": profile.ignore_system_files,
        "custom_excludes": list(profile.custom_excludes),
        "verify_after_copy": profile.verify_after_copy,
        "compare_hash_on_same_meta": profile.compare_hash_on_same_meta,
        "time_tolerance_sec": profile.time_tolerance_sec,
        "marker_id": profile.marker_id,
        "marker_relative_subpath": profile.marker_relative_subpath,
    }


def profile_from_dict(data: Dict[str, Any]) -> BackupProfile:
    raw_mode = data.get("conflict_mode", ConflictMode.UPDATE_NEWER.value)
    try:
        mode = ConflictMode(raw_mode)
    except ValueError:
        mode = ConflictMode.UPDATE_NEWER

    return BackupProfile(
        name=str(data.get("name", "Bez nazwy")),
        source_dir=str(data.get("source_dir", "")),
        dest_dir=str(data.get("dest_dir", "")),
        conflict_mode=mode,
        ignore_system_files=bool(data.get("ignore_system_files", True)),
        custom_excludes=[str(x) for x in data.get("custom_excludes", [])],
        verify_after_copy=bool(data.get("verify_after_copy", False)),
        compare_hash_on_same_meta=bool(data.get("compare_hash_on_same_meta", False)),
        time_tolerance_sec=float(data.get("time_tolerance_sec", 2.0)),
        marker_id=data.get("marker_id") or None,
        marker_relative_subpath=str(data.get("marker_relative_subpath", "")),
    )


class ConfigManager:
    """Odczytuje i zapisuje profile oraz ostatnie ustawienia w pliku JSON."""

    def __init__(self, config_path: Optional[Path] = None) -> None:
        self.config_path = config_path or (get_app_data_dir() / CONFIG_FILENAME)
        self.profiles: List[BackupProfile] = []
        self.last_profile_name: Optional[str] = None
        self.last_state: Dict[str, Any] = {}
        self.load()

    def load(self) -> None:
        if not self.config_path.exists():
            self.profiles = []
            self.last_profile_name = None
            self.last_state = {}
            return
        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self.profiles = []
            self.last_profile_name = None
            self.last_state = {}
            return

        self.profiles = [
            profile_from_dict(item)
            for item in raw.get("profiles", [])
            if isinstance(item, dict)
        ]
        self.last_profile_name = raw.get("last_profile_name")
        last_state = raw.get("last_state")
        self.last_state = last_state if isinstance(last_state, dict) else {}

    def save(self) -> None:
        self.config_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "version": 1,
            "last_profile_name": self.last_profile_name,
            "last_state": self.last_state,
            "profiles": [profile_to_dict(p) for p in self.profiles],
        }
        tmp_path = self.config_path.parent / f".{self.config_path.name}.{os.getpid()}.tmp"
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp_path.replace(self.config_path)

    def get_profile(self, name: str) -> Optional[BackupProfile]:
        for profile in self.profiles:
            if profile.name == name:
                return profile
        return None

    def upsert_profile(self, profile: BackupProfile) -> None:
        for idx, existing in enumerate(self.profiles):
            if existing.name.lower() == profile.name.lower():
                self.profiles[idx] = profile
                self.last_profile_name = profile.name
                self.save()
                return
        self.profiles.append(profile)
        self.last_profile_name = profile.name
        self.save()

    def delete_profile(self, name: str) -> bool:
        before = len(self.profiles)
        self.profiles = [p for p in self.profiles if p.name != name]
        if len(self.profiles) != before:
            if self.last_profile_name == name:
                self.last_profile_name = None
            self.save()
            return True
        return False

    def save_last_state(self, state: Dict[str, Any]) -> None:
        self.last_state = dict(state)
        self.save()


def create_drive_marker(
    dest_dir: Path,
    label: str = "Dysk kopii KopiaPlus",
    anchor_root: Optional[Path] = None,
) -> Tuple[str, str]:
    """
    Zapisuje (lub wykorzystuje istniejący) plik-znacznik na dysku docelowym,
    aby program mógł odnaleźć dysk nawet po zmianie litery USB w Windows.
    Zwraca parę: (marker_id, ścieżka względna folderu docelowego względem pliku-znacznika).
    """
    dest_resolved = dest_dir.resolve() if dest_dir.exists() else Path(dest_dir)

    def _read_existing_marker_id(marker_path: Path) -> Optional[str]:
        if not marker_path.exists():
            return None
        try:
            data = json.loads(marker_path.read_text(encoding="utf-8"))
            existing_id = data.get("marker_id")
            return str(existing_id) if existing_id else None
        except (OSError, json.JSONDecodeError):
            return None

    anchor_dir: Optional[Path] = None
    marker_id: Optional[str] = None

    candidate_root: Optional[Path] = anchor_root
    if candidate_root is None and dest_resolved.drive:
        drive_root = Path(dest_resolved.drive + "\\")
        if drive_root.exists():
            candidate_root = drive_root

    if candidate_root is not None:
        marker_path = candidate_root / MARKER_FILENAME
        existing = _read_existing_marker_id(marker_path)
        if existing:
            marker_id = existing
            anchor_dir = candidate_root
        else:
            new_id = uuid.uuid4().hex
            payload = {
                "app": "KopiaPlus",
                "marker_id": new_id,
                "label": label,
                "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            try:
                marker_path.write_text(
                    json.dumps(payload, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )
                marker_id = new_id
                anchor_dir = candidate_root
            except OSError:
                anchor_dir = None

    if anchor_dir is None or marker_id is None:
        dest_resolved.mkdir(parents=True, exist_ok=True)
        marker_path = dest_resolved / MARKER_FILENAME
        existing = _read_existing_marker_id(marker_path)
        if existing:
            marker_id = existing
        else:
            marker_id = uuid.uuid4().hex
            payload = {
                "app": "KopiaPlus",
                "marker_id": marker_id,
                "label": label,
                "created_at": datetime.datetime.now().isoformat(timespec="seconds"),
            }
            marker_path.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        anchor_dir = dest_resolved

    try:
        rel_subpath = str(dest_resolved.relative_to(anchor_dir))
        if rel_subpath == ".":
            rel_subpath = ""
    except ValueError:
        rel_subpath = ""

    return marker_id, rel_subpath


def find_destination_by_marker(
    marker_id: str,
    relative_subpath: str = "",
    search_roots: Optional[List[Path]] = None,
) -> Optional[Path]:
    """Przeszukuje dostępne dyski w poszukiwaniu pliku-znacznika o podanym ID."""
    if not marker_id:
        return None
    roots = search_roots if search_roots is not None else list_available_drives()
    for root in roots:
        marker_path = root / MARKER_FILENAME
        if not marker_path.exists():
            continue
        try:
            data = json.loads(marker_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if data.get("marker_id") == marker_id:
            return (root / relative_subpath) if relative_subpath else root
    return None
