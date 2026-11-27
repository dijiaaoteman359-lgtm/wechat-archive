# -*- coding: utf-8 -*-
"""文件管理页面测试。"""
import os
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["GUI_TEST_MODE"] = "1"
import sys, tempfile, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtWidgets import QApplication, QMessageBox
from gui.pages.files_page import FilesPage


def touch(p):
    with open(p, "w") as f:
        f.write("x")


class TestFilesPage(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        self.tmp = tempfile.mkdtemp()
        self.p = FilesPage()
        self.p.path_edit.setText(self.tmp)
        self.p._load_list()

    def test_dir_not_exist(self):
        self.p.path_edit.setText(os.path.join(self.tmp, "nope"))
        self.p._load_list()
        self.assertIn("不存在", self.p.status.text())

    def test_list_files(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        names = [self.p.table.item(i,0).text() for i in range(self.p.table.rowCount())]
        self.assertIn("a.txt", names)

    def test_path_readonly(self):
        self.assertTrue(self.p.path_edit.isReadOnly())

    def test_open_file(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch("os.startfile") as m:
            self.p._open_selected()
            m.assert_called_once()

    def test_open_folder(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch("subprocess.Popen") as m:
            self.p._open_containing_folder()
            m.assert_called_once()

    def test_open_file_error(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch("os.startfile", side_effect=OSError("denied")):
            self.p._open_selected()
        self.assertIn("失败", self.p.status.text())

    def test_open_folder_error(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch("subprocess.Popen", side_effect=OSError("denied")):
            self.p._open_containing_folder()
        self.assertIn("失败", self.p.status.text())

    def test_delete_yes(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes):
            self.p._delete_selected()
        self.assertFalse(os.path.exists(f))

    def test_delete_no(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.No):
            self.p._delete_selected()
        self.assertTrue(os.path.exists(f))
        self.assertIn("取消", self.p.status.text())

    def test_delete_oserror(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        with mock.patch.object(QMessageBox, "question", return_value=QMessageBox.Yes), \
             mock.patch("os.remove", side_effect=OSError("locked")):
            self.p._delete_selected()
        self.assertIn("失败", self.p.status.text())

    def test_delete_outside(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        self.p._selected_path = lambda: os.path.join(self.tmp, "..", "outside.txt")
        with mock.patch.object(QMessageBox, "question") as q:
            self.p._delete_selected()
        q.assert_not_called()
        self.assertIn("拒绝删除", self.p.status.text())

    def test_delete_dir(self):
        d = os.path.join(self.tmp, "sub")
        os.makedirs(d)
        self.p._load_list()
        for i in range(self.p.table.rowCount()):
            if self.p.table.item(i,0).text() == "sub":
                self.p.table.setCurrentCell(i, 0)
                break
        with mock.patch.object(QMessageBox, "question") as q:
            self.p._delete_selected()
        q.assert_not_called()
        self.assertIn("文件夹", self.p.status.text())

    def test_deleted_external(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        os.remove(f)
        self.p.table.setCurrentCell(0, 0)
        self.p._open_selected()
        self.assertIn("不是普通文件", self.p.status.text())

    def test_refresh(self):
        touch(os.path.join(self.tmp, "a.txt"))
        self.p._load_list()
        n = self.p.table.rowCount()
        touch(os.path.join(self.tmp, "b.txt"))
        self.p._load_list()
        self.assertEqual(self.p.table.rowCount(), n + 1)

    def test_open_folder_deleted_external(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        os.remove(f)
        self.p.table.setCurrentCell(0, 0)
        with mock.patch("subprocess.Popen") as m:
            self.p._open_containing_folder()
        m.assert_not_called()
        self.assertIn("不是普通文件", self.p.status.text())

    def test_delete_after_deleted_external(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        os.remove(f)
        self.p.table.setCurrentCell(0, 0)
        with mock.patch.object(QMessageBox, "question") as q:
            self.p._delete_selected()
        q.assert_not_called()
        self.assertIn("不存在", self.p.status.text())

    def test_scandir_error(self):
        with mock.patch("os.scandir", side_effect=OSError("denied")):
            self.p._load_list()
        self.assertIn("无法访问", self.p.status.text())

    def test_stat_error_skipped(self):
        touch(os.path.join(self.tmp, "good.txt"))
        real_scandir = os.scandir
        class FakeEntry:
            def __init__(self, name, bad=False):
                self.name = name
                self._bad = bad
            def is_dir(self, follow_symlinks=True):
                return False
            def stat(self):
                if self._bad:
                    raise OSError("stat fail")
                return os.stat_result((0,0,0,0,0,0,100,0,0,0))
        def fake(path):
            for e in [FakeEntry("good.txt"), FakeEntry("bad.txt", bad=True)]:
                yield e
            return list(real_scandir(path)).__iter__()
        with mock.patch("os.scandir", side_effect=fake):
            self.p._load_list()
        names = [self.p.table.item(i,0).text() for i in range(self.p.table.rowCount())]
        self.assertIn("good.txt", names)
        self.assertNotIn("bad.txt", names)

    def test_delete_during_dialog(self):
        f = os.path.join(self.tmp, "a.txt")
        touch(f)
        self.p._load_list()
        self.p.table.setCurrentCell(0, 0)
        real_remove = os.remove
        def side_effect(*a, **kw):
            real_remove(f)
            return QMessageBox.Yes
        with mock.patch.object(QMessageBox, "question", side_effect=side_effect), \
             mock.patch("os.remove") as rm:
            self.p._delete_selected()
        rm.assert_not_called()
        self.assertIn("状态已变化", self.p.status.text())

    def test_symlink(self):
        target = os.path.join(self.tmp, "real.txt")
        touch(target)
        link = os.path.join(self.tmp, "link.txt")
        try:
            os.symlink(target, link)
        except (OSError, NotImplementedError) as e:
            self.skipTest(f"无法创建符号链接: {e}")
        self.p._load_list()
        for i in range(self.p.table.rowCount()):
            if self.p.table.item(i,0).text() == "link.txt":
                self.p.table.setCurrentCell(i, 0)
                break
        else:
            self.fail("符号链接未出现在列表")
        self.p._open_selected()
        self.assertIn("不是普通文件", self.p.status.text())
        self.p._delete_selected()
        self.assertIn("符号链接", self.p.status.text())


if __name__ == "__main__":
    unittest.main(verbosity=2)
