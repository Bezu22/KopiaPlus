"""Testy silnika atomowego kopiowania, polityk konfliktów i odporności na błędy."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import List, Optional
from unittest import mock

from kopiaplus import compat
from kopiaplus.copier import (
    FAT32_MAX_FILE_SIZE,
    _atomic_replace,
    _friendly_os_error,
    atomic_copy_file,
    execute_backup,
)
from kopiaplus.models import (
    ConflictMode,
    ConflictPromptInfo,
    ConflictResolution,
    UserDecision,
)
from kopiaplus.scanner import scan_folders
from kopiaplus.utils import TEMP_SUFFIX


def _write_file(path: Path, content: bytes, mtime: Optional[float] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(str(path), (mtime, mtime))


class TestCopier(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.src = self.root / "src"
        self.dst = self.root / "dst"
        self.src.mkdir()
        self.dst.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_atomic_copy_preserves_content_mtime_and_no_leftover_tmp(self) -> None:
        mtime = 1_700_123_456.0
        src_file = self.src / "sub" / "raport.pdf"
        dst_file = self.dst / "sub" / "raport.pdf"
        _write_file(src_file, b"PDF-CONTENT-12345" * 100, mtime)

        written = atomic_copy_file(src_file, dst_file, verify_after_copy=True)
        self.assertEqual(written, src_file.stat().st_size)
        self.assertEqual(dst_file.read_bytes(), src_file.read_bytes())
        self.assertAlmostEqual(dst_file.stat().st_mtime, mtime, delta=1.5)

        leftovers = list(dst_file.parent.glob(f"*{TEMP_SUFFIX}"))
        self.assertEqual(leftovers, [])

    def test_never_auto_deletes_destination_files(self) -> None:
        _write_file(self.src / "a.txt", b"new-a")
        _write_file(self.dst / "only_in_backup.txt", b"precious archive")

        plan = scan_folders(self.src, self.dst, ConflictMode.OVERWRITE_ALL)
        res = execute_backup(plan)

        self.assertEqual(res.copied_new, 1)
        self.assertTrue((self.dst / "only_in_backup.txt").exists())
        self.assertEqual((self.dst / "only_in_backup.txt").read_bytes(), b"precious archive")

    def test_ask_user_keep_both_overwrite_skip_and_apply_to_all(self) -> None:
        base = 1_700_000_000.0
        _write_file(self.src / "1_skip.txt", b"new1", base + 10)
        _write_file(self.dst / "1_skip.txt", b"old1", base)

        _write_file(self.src / "2_over.txt", b"new2", base + 10)
        _write_file(self.dst / "2_over.txt", b"old2", base)

        _write_file(self.src / "3_both.txt", b"new3", base + 10)
        _write_file(self.dst / "3_both.txt", b"old3", base)

        _write_file(self.src / "4_all_both.txt", b"new4", base + 10)
        _write_file(self.dst / "4_all_both.txt", b"old4", base)

        prompts: List[str] = []

        def resolver(info: ConflictPromptInfo) -> ConflictResolution:
            name = info.relative_path.name
            prompts.append(name)
            if name == "1_skip.txt":
                return ConflictResolution(UserDecision.SKIP, apply_to_all=False)
            if name == "2_over.txt":
                return ConflictResolution(UserDecision.OVERWRITE, apply_to_all=False)
            # Przy trzecim pliku włączamy 'Zastosuj dla wszystkich' -> czwarty nie powinien już pytać
            return ConflictResolution(UserDecision.KEEP_BOTH, apply_to_all=True)

        plan = scan_folders(self.src, self.dst, ConflictMode.ASK_USER)
        res = execute_backup(plan, conflict_resolver=resolver)

        # Tylko 3 pytania zamiast 4 dzięki apply_to_all=True
        self.assertEqual(prompts, ["1_skip.txt", "2_over.txt", "3_both.txt"])
        self.assertEqual(res.skipped, 1)
        self.assertEqual(res.overwritten, 1)
        self.assertEqual(res.kept_both, 2)

        self.assertEqual((self.dst / "1_skip.txt").read_bytes(), b"old1")
        self.assertEqual((self.dst / "2_over.txt").read_bytes(), b"new2")
        self.assertEqual((self.dst / "3_both.txt").read_bytes(), b"old3")
        self.assertEqual((self.dst / "3_both (kopia 2).txt").read_bytes(), b"new3")
        self.assertEqual((self.dst / "4_all_both.txt").read_bytes(), b"old4")
        self.assertEqual((self.dst / "4_all_both (kopia 2).txt").read_bytes(), b"new4")

    def test_error_on_single_file_does_not_abort_remaining_files(self) -> None:
        _write_file(self.src / "a_good.txt", b"good1")
        _write_file(self.src / "b_missing.txt", b"will vanish")
        _write_file(self.src / "c_good.txt", b"good2")

        plan = scan_folders(self.src, self.dst, ConflictMode.UPDATE_NEWER)
        # Symulacja zniknięcia / błędu odczytu pliku pomiędzy skanowaniem a kopiowaniem
        (self.src / "b_missing.txt").unlink()

        res = execute_backup(plan, verify_after_copy=True)
        self.assertEqual(res.copied_new, 2)
        self.assertEqual(res.verified_count, 2)
        self.assertEqual(len(res.errors), 1)
        self.assertEqual(res.errors[0].relative_path, Path("b_missing.txt"))
        self.assertTrue((self.dst / "a_good.txt").exists())
        self.assertTrue((self.dst / "c_good.txt").exists())

    def test_atomic_replace_retries_on_transient_antivirus_lock(self) -> None:
        tmp_f = self.dst / ".doc.tmp"
        dst_f = self.dst / "doc.txt"
        tmp_f.write_bytes(b"fresh")
        dst_f.write_bytes(b"old")

        real_replace = os.replace
        calls = {"count": 0}

        def flaky_replace(src: str, dst: str) -> None:
            calls["count"] += 1
            if calls["count"] < 3:
                raise PermissionError("Chwilowa blokada antywirusa")
            real_replace(src, dst)

        with mock.patch("kopiaplus.copier.os.replace", side_effect=flaky_replace), mock.patch(
            "kopiaplus.copier.time.sleep", return_value=None
        ):
            _atomic_replace(tmp_f, dst_f)

        self.assertEqual(calls["count"], 3)
        self.assertEqual(dst_f.read_bytes(), b"fresh")

    def test_fat32_4gb_friendly_error_and_sleep_guard(self) -> None:
        err = OSError(28, "No space left on device")
        with mock.patch("kopiaplus.copier.get_volume_filesystem", return_value="FAT32"):
            msg = _friendly_os_error(
                err, file_size=FAT32_MAX_FILE_SIZE + 1024, dest_path=self.dst / "big.iso"
            )
        self.assertIn("FAT32", msg)
        self.assertIn("4 GB", msg)

        with compat.prevent_system_sleep():
            self.assertIsNotNone(compat.get_volume_filesystem(self.dst))


if __name__ == "__main__":
    unittest.main()
