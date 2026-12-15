"""Testy konfiguracji, profili, znacznika USB i generatora raportów."""

from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path

from kopiaplus.config import (
    ConfigManager,
    MARKER_FILENAME,
    create_drive_marker,
    find_destination_by_marker,
)
from kopiaplus.logger import write_session_report
from kopiaplus.models import (
    BackupProfile,
    ConflictMode,
    CopyError,
    CopyFileRecord,
    CopyResult,
    FileAction,
)


class TestConfigAndLogger(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_profile_persistence_and_delete(self) -> None:
        cfg_path = self.root / "kopiaplus_config.json"
        mgr = ConfigManager(config_path=cfg_path)

        prof = BackupProfile(
            name="Dokumenty -> USB",
            source_dir="C:\\Docs",
            dest_dir="E:\\Backup",
            conflict_mode=ConflictMode.ASK_USER,
            custom_excludes=["*.bak", "temp"],
            verify_after_copy=True,
        )
        mgr.upsert_profile(prof)

        reloaded = ConfigManager(config_path=cfg_path)
        self.assertEqual(len(reloaded.profiles), 1)
        loaded = reloaded.get_profile("Dokumenty -> USB")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.conflict_mode, ConflictMode.ASK_USER)
        self.assertTrue(loaded.verify_after_copy)
        self.assertEqual(loaded.custom_excludes, ["*.bak", "temp"])

        self.assertTrue(reloaded.delete_profile("Dokumenty -> USB"))
        self.assertEqual(len(reloaded.profiles), 0)

    def test_usb_marker_discovery(self) -> None:
        fake_drive_f = self.root / "DriveF"
        target = fake_drive_f / "Kopie" / "Zdjecia"
        target.mkdir(parents=True)

        # Symuluj znacznik w katalogu głównym dysku
        marker_id = "test-marker-123"
        (fake_drive_f / MARKER_FILENAME).write_text(
            f'{{"marker_id": "{marker_id}", "label": "Pendrive"}}',
            encoding="utf-8",
        )

        found = find_destination_by_marker(
            marker_id=marker_id,
            relative_subpath="Kopie\\Zdjecia",
            search_roots=[self.root / "EmptyDrive", fake_drive_f],
        )
        self.assertEqual(found, target)

        # Test create_drive_marker z bezpiecznym anchor_root (nie dotyka C:\) i ponownym użyciem ID
        usb_root = self.root / "usb_sim"
        folder_a = usb_root / "KopiaA"
        folder_b = usb_root / "KopiaB"
        folder_a.mkdir(parents=True)
        folder_b.mkdir(parents=True)
        id_a, rel_a = create_drive_marker(folder_a, label="Test", anchor_root=usb_root)
        id_b, rel_b = create_drive_marker(folder_b, label="Test2", anchor_root=usb_root)
        self.assertEqual(id_a, id_b)
        self.assertEqual(rel_a, "KopiaA")
        self.assertEqual(rel_b, "KopiaB")
        self.assertEqual(
            find_destination_by_marker(id_a, rel_a, search_roots=[usb_root]),
            folder_a,
        )

    def test_write_session_report(self) -> None:
        now = time.time()
        res = CopyResult(
            source_dir=Path("C:\\Zrodlo"),
            dest_dir=Path("E:\\Kopia"),
            mode=ConflictMode.UPDATE_NEWER,
            started_at=now - 12.0,
            finished_at=now,
            copied_new=1,
            overwritten=1,
            skipped=2,
            bytes_copied=2048,
            errors=[
                CopyError(
                    relative_path=Path("otwarty.xlsx"),
                    source_path=Path("C:\\Zrodlo\\otwarty.xlsx"),
                    dest_path=Path("E:\\Kopia\\otwarty.xlsx"),
                    message="Plik jest obecnie otwarty lub zablokowany przez inny program.",
                )
            ],
            records=[
                CopyFileRecord(Path("nowy.txt"), FileAction.COPY_NEW, 1024, "Skopiowano nowy plik"),
                CopyFileRecord(
                    Path("zmieniony.txt"), FileAction.UPDATE_OVERWRITE, 1024, "Nowsza wersja"
                ),
            ],
        )

        log_path = write_session_report(res, profile_name="TestProfil", logs_dir=self.root / "logs")
        self.assertTrue(log_path.exists())
        text = log_path.read_text(encoding="utf-8")
        self.assertIn("ZAKOŃCZONO Z BŁĘDAMI (1)", text)
        self.assertIn("TestProfil", text)
        self.assertIn("otwarty.xlsx", text)
        self.assertIn("nowy.txt", text)


if __name__ == "__main__":
    unittest.main()
