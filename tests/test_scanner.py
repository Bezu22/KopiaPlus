"""Testy silnika skanowania, tolerancji czasu, filtrów i walidacji ścieżek."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from typing import Optional

from kopiaplus.models import ConflictMode, FileAction
from kopiaplus.scanner import scan_folders
from kopiaplus.utils import validate_folder_pair


def _write_file(path: Path, content: bytes, mtime: Optional[float] = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    if mtime is not None:
        os.utime(str(path), (mtime, mtime))


class TestScanner(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.src = self.root / "src"
        self.dst = self.root / "dst"
        self.src.mkdir()
        self.dst.mkdir()

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_update_newer_respects_timestamp_tolerance_and_size(self) -> None:
        base_time = 1_700_000_000.0
        # 1. Nowy plik
        _write_file(self.src / "new.txt", b"hello", base_time)
        # 2. Plik w granicy tolerancji 2.0 s (źródło starsze lub nowsze o 1.5 s) -> POMIŃ
        _write_file(self.src / "within_tol.txt", b"same", base_time + 1.5)
        _write_file(self.dst / "within_tol.txt", b"same", base_time)
        # 3. Plik nowszy o 5 s -> ZASTĄP
        _write_file(self.src / "newer.txt", b"same", base_time + 5.0)
        _write_file(self.dst / "newer.txt", b"same", base_time)
        # 4. Plik o tej samej dacie, ale innym rozmiarze -> ZASTĄP
        _write_file(self.src / "diff_size.txt", b"longer content", base_time)
        _write_file(self.dst / "diff_size.txt", b"short", base_time)
        # 5. Plik starszy w źródle (kopia nowsza) o tym samym rozmiarze -> POMIŃ
        _write_file(self.src / "older_src.txt", b"abcd", base_time - 10.0)
        _write_file(self.dst / "older_src.txt", b"abcd", base_time)

        summary = scan_folders(
            self.src, self.dst, ConflictMode.UPDATE_NEWER, time_tolerance_sec=2.0
        )
        by_name = {str(i.relative_path): i.action for i in summary.items}

        self.assertEqual(by_name["new.txt"], FileAction.COPY_NEW)
        self.assertEqual(by_name["within_tol.txt"], FileAction.SKIP)
        self.assertEqual(by_name["newer.txt"], FileAction.UPDATE_OVERWRITE)
        self.assertEqual(by_name["diff_size.txt"], FileAction.UPDATE_OVERWRITE)
        self.assertEqual(by_name["older_src.txt"], FileAction.SKIP)
        self.assertEqual(summary.new_count, 1)
        self.assertEqual(summary.overwrite_count, 2)
        self.assertEqual(summary.skip_count, 2)

    def test_compare_hash_on_same_meta(self) -> None:
        base_time = 1_700_000_000.0
        _write_file(self.src / "secret.bin", b"AAAA", base_time)
        _write_file(self.dst / "secret.bin", b"BBBB", base_time)

        without_hash = scan_folders(
            self.src, self.dst, ConflictMode.UPDATE_NEWER, compare_hash_on_same_meta=False
        )
        self.assertEqual(without_hash.items[0].action, FileAction.SKIP)

        with_hash = scan_folders(
            self.src, self.dst, ConflictMode.UPDATE_NEWER, compare_hash_on_same_meta=True
        )
        self.assertEqual(with_hash.items[0].action, FileAction.UPDATE_OVERWRITE)

    def test_skip_existing_overwrite_all_and_ask_user_modes(self) -> None:
        base_time = 1_700_000_000.0
        _write_file(self.src / "only_new.txt", b"1", base_time)
        _write_file(self.src / "existing.txt", b"updated", base_time + 100)
        _write_file(self.dst / "existing.txt", b"old", base_time)

        s_skip = scan_folders(self.src, self.dst, ConflictMode.SKIP_EXISTING)
        self.assertEqual(
            {str(i.relative_path): i.action for i in s_skip.items},
            {"only_new.txt": FileAction.COPY_NEW, "existing.txt": FileAction.SKIP},
        )

        s_over = scan_folders(self.src, self.dst, ConflictMode.OVERWRITE_ALL)
        self.assertEqual(
            {str(i.relative_path): i.action for i in s_over.items},
            {"only_new.txt": FileAction.COPY_NEW, "existing.txt": FileAction.UPDATE_OVERWRITE},
        )

        s_ask = scan_folders(self.src, self.dst, ConflictMode.ASK_USER)
        self.assertEqual(
            {str(i.relative_path): i.action for i in s_ask.items},
            {"only_new.txt": FileAction.COPY_NEW, "existing.txt": FileAction.ASK},
        )

    def test_system_and_custom_exclusions(self) -> None:
        _write_file(self.src / "dokument.docx", b"ok")
        _write_file(self.src / "~$dokument.docx", b"lock")
        _write_file(self.src / "Thumbs.db", b"thumbs")
        _write_file(self.src / "desktop.ini", b"ini")
        _write_file(self.src / "temp_dir" / "a.txt", b"ignored dir")
        _write_file(self.src / "backup.bak", b"ignored ext")

        summary = scan_folders(
            self.src,
            self.dst,
            ConflictMode.UPDATE_NEWER,
            ignore_system_files=True,
            custom_excludes=["*.bak", "temp_dir"],
        )
        names = [str(i.relative_path) for i in summary.items]
        self.assertEqual(names, ["dokument.docx"])
        self.assertGreaterEqual(summary.ignored_count, 4)

    def test_validate_folder_pair(self) -> None:
        ok, _ = validate_folder_pair(str(self.src), str(self.dst))
        self.assertTrue(ok)

        ok_same, msg_same = validate_folder_pair(str(self.src), str(self.src))
        self.assertFalse(ok_same)
        self.assertIn("takie same", msg_same)

        nested_dst = self.src / "inside"
        ok_nested, msg_nested = validate_folder_pair(str(self.src), str(nested_dst))
        self.assertFalse(ok_nested)
        self.assertIn("wewnątrz", msg_nested)

        nested_src = self.dst / "inside_src"
        nested_src.mkdir()
        ok_rev, _ = validate_folder_pair(str(nested_src), str(self.dst))
        self.assertFalse(ok_rev)


if __name__ == "__main__":
    unittest.main()
