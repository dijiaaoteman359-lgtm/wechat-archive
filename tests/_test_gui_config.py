# -*- coding: utf-8 -*-
"""配置管理测试。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox
from PySide6.QtCore import QSettings
from gui.config import is_valid_dir, set_output_dir, get_output_dir, APP_ORG, APP_NAME, KEY_OUTPUT_DIR
from gui.pages.settings_page import SettingsPage
from gui.pages.export_page import ExportPage
from gui.main_window import MainWindow


class TestConfig(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp()
        s = QSettings(APP_ORG, APP_NAME)
        self.old = s.value(KEY_OUTPUT_DIR, None)
        self._had_key = s.contains(KEY_OUTPUT_DIR)

    def tearDown(self):
        s = QSettings(APP_ORG, APP_NAME)
        if self._had_key:
            s.setValue(KEY_OUTPUT_DIR, self.old if self.old is not None else "")
        else:
            s.remove(KEY_OUTPUT_DIR)
        s.sync()

    def test_valid_dir(self):
        ok, _ = is_valid_dir(self.tmp)
        self.assertTrue(ok)

    def test_existing_write_test_not_overwritten(self):
        f = os.path.join(self.tmp, ".write_test")
        with open(f, "w") as fp:
            fp.write("keepme")
        is_valid_dir(self.tmp)
        with open(f) as fp:
            self.assertEqual(fp.read(), "keepme")

    def test_empty_dir(self):
        ok, _ = is_valid_dir("")
        self.assertFalse(ok)

    def test_nonexistent_dir(self):
        ok, _ = is_valid_dir(os.path.join(self.tmp, "nope"))
        self.assertFalse(ok)

    def test_file_not_dir(self):
        f = os.path.join(self.tmp, "a.txt")
        open(f, "w").close()
        ok, _ = is_valid_dir(f)
        self.assertFalse(ok)

    def test_set_and_get(self):
        ok, _ = set_output_dir(self.tmp)
        self.assertTrue(ok)
        self.assertEqual(get_output_dir(), self.tmp)


class TestSignal(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp()
        s = QSettings(APP_ORG, APP_NAME)
        self.old = s.value(KEY_OUTPUT_DIR, None)
        self._had_key = s.contains(KEY_OUTPUT_DIR)

    def tearDown(self):
        s = QSettings(APP_ORG, APP_NAME)
        if self._had_key:
            s.setValue(KEY_OUTPUT_DIR, self.old if self.old is not None else "")
        else:
            s.remove(KEY_OUTPUT_DIR)
        s.sync()

    def test_main_window_forward(self):
        w = MainWindow()
        w.settings.out_dir_edit.setText(self.tmp)
        w.settings._save()
        self.assertEqual(w.export.out_dir_edit.text(), self.tmp)
        self.assertEqual(w.files.path_edit.text(), self.tmp)

    def test_browse_not_overwritten(self):
        w = MainWindow()
        other = tempfile.mkdtemp()
        w.export.out_dir_edit.setText(other)
        w.export._using_custom_dir = True
        w.settings.out_dir_edit.setText(self.tmp)
        w.settings._save()
        self.assertEqual(w.export.out_dir_edit.text(), other)

    def test_save_fail_no_signal(self):
        from unittest import mock
        p = SettingsPage()
        p.out_dir_edit.setText(os.path.join(self.tmp, "nope"))
        caught = []
        p.output_dir_changed.connect(lambda x: caught.append(x))
        with mock.patch.object(QMessageBox, "warning"):
            p._save()
        self.assertEqual(caught, [])

    def test_no_leftover_tempfile(self):
        from gui.config import test_dir_writable
        before = set(os.listdir(self.tmp))
        test_dir_writable(self.tmp)
        after = set(os.listdir(self.tmp))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main(verbosity=2)
