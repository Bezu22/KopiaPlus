"""Smoke-testy obu warstw GUI (nowoczesnej i klasycznej), responsywności, ikony i startu."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import main as app_main
from kopiaplus import compat
from kopiaplus.config import ConfigManager
from kopiaplus.models import ConflictMode, ConflictPromptInfo
from kopiaplus.scanner import scan_folders
from kopiaplus.ui.app_tk import (
    ClassicAboutDialog,
    ClassicConflictDialog,
    ClassicPreviewDialog,
    ClassicProfileNameDialog,
    KopiaPlusClassicApp,
)
from kopiaplus.utils import to_fs_path

try:
    import customtkinter  # noqa: F401
    from kopiaplus.ui.app import AboutDialog, KopiaPlusApp, ProfileNameDialog
    from kopiaplus.ui.conflict_dialog import ConflictDialog
    from kopiaplus.ui.preview_dialog import PreviewDialog

    HAS_CTK = True
except Exception:
    HAS_CTK = False


class TestCompatAndUI(unittest.TestCase):
    def test_compat_detects_legacy_windows_and_selects_classic_ui(self) -> None:
        with mock.patch.object(compat, "get_windows_version", return_value=(6, 1, 7601)):
            self.assertTrue(compat.is_legacy_windows())
            ui_mode, _ = compat.detect_preferred_ui("auto")
            self.assertEqual(ui_mode, "classic")

        with mock.patch.object(compat, "get_windows_version", return_value=(10, 0, 22631)):
            self.assertFalse(compat.is_legacy_windows())
            ui_mode, _ = compat.detect_preferred_ui("classic")
            self.assertEqual(ui_mode, "classic")

        compat.configure_dpi_awareness()
        compat.set_windows_app_id()
        self.assertIn("Python", compat.get_system_summary())

        icon_path = compat.get_resource_path("icon.ico")
        self.assertIsNotNone(icon_path)
        assert icon_path is not None
        self.assertTrue(icon_path.exists())

    def test_main_fallback_survives_when_stderr_is_none(self) -> None:
        """W trybie PyInstaller --windowed sys.stderr ma wartość None — fallback nie może się wyłożyć."""
        with mock.patch.object(app_main, "detect_preferred_ui", return_value=("modern", "test")), mock.patch(
            "kopiaplus.ui.app.run_gui", side_effect=RuntimeError("CTk init error")
        ), mock.patch("kopiaplus.ui.app_tk.run_classic_gui") as mock_classic, mock.patch.object(
            app_main, "log_startup_issue", return_value=None
        ), mock.patch.object(
            app_main.sys, "stderr", None
        ):
            rc = app_main.main(["--ui", "auto"])
            self.assertEqual(rc, 0)
            mock_classic.assert_called_once()

    def test_windows_long_path_prefix(self) -> None:
        if os.name != "nt":
            return
        short_p = Path("C:\\temp\\a.txt")
        self.assertFalse(to_fs_path(short_p).startswith("\\\\?\\"))

        deep = Path("C:\\" + "\\".join(["folder_dlugi_nazwa"] * 18) + "\\plik.txt")
        converted = to_fs_path(deep)
        self.assertTrue(converted.startswith("\\\\?\\"))

    @unittest.skipUnless(HAS_CTK, "CustomTkinter nie jest zainstalowany w tym środowisku")
    def test_modern_window_and_dialogs_instantiate_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            dst = root / "dst"
            src.mkdir()
            dst.mkdir()
            (src / "test.txt").write_text("abc", encoding="utf-8")
            (dst / "test.txt").write_text("old", encoding="utf-8")

            cfg = ConfigManager(config_path=root / "cfg.json")
            app = KopiaPlusApp(config_manager=cfg)
            app.withdraw()
            try:
                app.update_idletasks()
                app._source_var.set(str(src))
                app._dest_var.set(str(dst))
                for mode in ConflictMode:
                    app._select_mode(mode)
                app._toggle_advanced()
                app._toggle_advanced()
                app._relayout_mode_cards(560)
                self.assertEqual(app._mode_cols, 1)
                app._relayout_mode_cards(840)
                self.assertEqual(app._mode_cols, 2)
                app.update_idletasks()

                prof_dlg = ProfileNameDialog(app, initial_value="Test")
                prof_dlg.withdraw()
                prof_dlg.update_idletasks()
                prof_dlg._cancel()

                about_dlg = AboutDialog(app)
                about_dlg.withdraw()
                about_dlg.update_idletasks()
                about_dlg._close()

                summary = scan_folders(src, dst, ConflictMode.UPDATE_NEWER)
                preview = PreviewDialog(app, summary)
                preview.withdraw()
                preview.update_idletasks()
                preview._set_filter("ALL")
                preview._close()

                info = ConflictPromptInfo(
                    relative_path=Path("test.txt"),
                    source_path=src / "test.txt",
                    dest_path=dst / "test.txt",
                    source_size=3,
                    source_mtime=1_700_000_010.0,
                    dest_size=3,
                    dest_mtime=1_700_000_000.0,
                )
                conflict = ConflictDialog(app, info)
                conflict.withdraw()
                conflict.update_idletasks()
                conflict.grab_release()
                conflict.destroy()
            finally:
                app.destroy()

    def test_classic_window_and_dialogs_instantiate_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "src"
            dst = root / "dst"
            src.mkdir()
            dst.mkdir()
            (src / "test.txt").write_text("abc", encoding="utf-8")
            (dst / "test.txt").write_text("old", encoding="utf-8")

            cfg = ConfigManager(config_path=root / "cfg_classic.json")
            app = KopiaPlusClassicApp(config_manager=cfg)
            app.withdraw()
            try:
                app.update_idletasks()
                app._source_var.set(str(src))
                app._dest_var.set(str(dst))
                for mode in ConflictMode:
                    app._select_mode(mode)
                app._toggle_advanced()
                app._toggle_advanced()
                app._relayout_mode_cards(560)
                self.assertEqual(app._mode_cols, 1)
                app._relayout_mode_cards(840)
                self.assertEqual(app._mode_cols, 2)
                app.update_idletasks()

                prof_dlg = ClassicProfileNameDialog(app, initial_value="Test")
                prof_dlg.withdraw()
                prof_dlg.update_idletasks()
                prof_dlg._cancel()

                about_dlg = ClassicAboutDialog(app)
                about_dlg.withdraw()
                about_dlg.update_idletasks()
                about_dlg._close()

                summary = scan_folders(src, dst, ConflictMode.UPDATE_NEWER)
                preview = ClassicPreviewDialog(app, summary)
                preview.withdraw()
                preview.update_idletasks()
                preview._set_filter("ALL")
                preview._close()

                info = ConflictPromptInfo(
                    relative_path=Path("test.txt"),
                    source_path=src / "test.txt",
                    dest_path=dst / "test.txt",
                    source_size=3,
                    source_mtime=1_700_000_010.0,
                    dest_size=3,
                    dest_mtime=1_700_000_000.0,
                )
                conflict = ClassicConflictDialog(app, info)
                conflict.withdraw()
                conflict.update_idletasks()
                conflict.grab_release()
                conflict.destroy()
            finally:
                app.destroy()


if __name__ == "__main__":
    unittest.main()
