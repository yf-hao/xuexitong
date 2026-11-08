import os
import unittest
import json
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtCore import QDateTime
from PyQt6.QtWidgets import (
    QApplication, QDialog, QGroupBox, QMessageBox, QPushButton,
)

from ui.theme import DARK_THEME, LIGHT_THEME
from ui.dialogs.exam_publish_dialog import ExamPublishDialog
from ui.main_window import MainWindow
from ui.views.exam_view import (
    ExamPaperFolderSelectDialog, ExamView, _folder_tree_stylesheet,
)


_APP = QApplication.instance() or QApplication(["exam-paper-library-ui-tests"])


class ExamPaperLibraryUITests(unittest.TestCase):
    def setUp(self):
        self.view = ExamView(None, lambda: "", lambda: "")

    def tearDown(self):
        self.view.close()
        self.view.deleteLater()

    def test_switching_to_exam_tab_reloads_exam_list(self):
        with patch.object(self.view, "on_show") as load_exam_list:
            self.view._on_tab_changed(0)

        load_exam_list.assert_called_once_with()

    def test_on_show_refreshes_the_selected_exam_subtab(self):
        self.view.tabs.setCurrentWidget(self.view.library_page)
        with patch.object(
            self.view, "_load_exam_paper_library"
        ) as load_library:
            self.view.on_show()

        load_library.assert_called_once_with()

    def test_course_change_clears_stale_exam_and_library_data(self):
        self.view.exam_table.setRowCount(2)
        self.view.library_table.setRowCount(1)
        self.view._library_loaded = True
        self.view._library_course_id = "old-course"
        self.view._library_class_id = "old-class"
        self.view._library_folder_path = [("folder-1", "旧文件夹")]
        self.view._library_form_fields = {"page": "old"}

        self.view.on_course_changed()

        self.assertEqual(self.view.exam_table.rowCount(), 0)
        self.assertEqual(self.view.library_table.rowCount(), 0)
        self.assertFalse(self.view._library_loaded)
        self.assertEqual(self.view._library_course_id, "")
        self.assertEqual(self.view._library_class_id, "")
        self.assertEqual(self.view._library_folder_path, [])
        self.assertEqual(self.view._library_form_fields, {})

    def test_class_change_reloads_exam_view_after_parameters_refresh(self):
        exam_view = Mock()
        main_window = SimpleNamespace(
            _clear_startup_retry=Mock(),
            _startup_retry_messages={},
            status_label=Mock(),
            nav_list=Mock(),
            last_nav_title=None,
            stacked_widget=Mock(),
            exam_view=exam_view,
        )
        main_window.nav_list.topLevelItemCount.return_value = 1
        main_window.nav_list.currentItem.return_value = None
        main_window.stacked_widget.currentWidget.return_value = exam_view

        MainWindow.on_class_params_refreshed(main_window, {}, None)

        exam_view.on_show.assert_called_once_with()

    def test_library_root_cache_is_invalidated_when_class_changes(self):
        course_params = {"courseid": "course-1"}
        self.view.crawler = SimpleNamespace(
            session_manager=SimpleNamespace(course_params=course_params)
        )
        self.view.get_class_id_callback = lambda: "class-new"
        self.view._library_loaded = True
        self.view._library_course_id = "course-1"
        self.view._library_class_id = "class-old"
        self.view._start_exam_paper_library_load = Mock()

        self.view._load_exam_paper_library()

        self.view._start_exam_paper_library_load.assert_called_once_with(
            course_params,
            class_id="class-new",
        )

    def test_context_menu_routes_paper_actions(self):
        self.view._rename_exam_paper = Mock()
        self.view._move_exam_paper = Mock()
        self.view._copy_exam_paper = Mock()
        self.view._delete_exam_paper = Mock()
        menu = self.view._create_library_context_menu(
            "示例试卷", "paper-1"
        )

        self.assertEqual(
            [action.text() for action in menu.actions()],
            ["✏️ 重命名", "", "📁 移动到", "📋 复制", "🗑️ 删除"],
        )
        self.assertIn("QMenu::item:selected", menu.styleSheet())
        self.assertTrue(
            any(color in menu.styleSheet() for color in ("#094771", "#0969da"))
        )

        menu.actions()[0].trigger()
        self.view._rename_exam_paper.assert_called_once_with(
            "paper-1", "示例试卷"
        )
        menu.actions()[2].trigger()
        self.view._move_exam_paper.assert_called_once_with(
            "paper-1", "示例试卷"
        )
        menu.actions()[3].trigger()
        self.view._copy_exam_paper.assert_called_once_with("paper-1")
        menu.actions()[4].trigger()
        self.view._delete_exam_paper.assert_called_once_with(
            "paper-1", "示例试卷"
        )
        menu.deleteLater()

    def test_folder_tree_has_hover_selection_and_footer_controls(self):
        session = Mock()
        dialog = ExamPaperFolderSelectDialog(
            [{
                "id": "folder-1",
                "name": "目标文件夹",
                "children": False,
            }],
            session,
            {"courseid": "course-1", "cpi": "cpi-1"},
            "class-1",
            self.view,
        )

        root = dialog.folder_tree.topLevelItem(0)
        self.assertEqual(root.text(0), "根目录")
        self.assertTrue(root.isExpanded())
        self.assertEqual(root.childCount(), 1)
        style = dialog.folder_tree.styleSheet()
        self.assertIn("QTreeWidget::item:hover", style)
        self.assertIn(
            "QTreeWidget::item:selected", style
        )
        self.assertEqual(dialog.status_label.text(), "")
        self.assertFalse(dialog.status_label.isVisible())
        self.assertIn(
            DARK_THEME.hover_bg, _folder_tree_stylesheet(DARK_THEME)
        )
        self.assertIn(
            LIGHT_THEME.accent, _folder_tree_stylesheet(LIGHT_THEME)
        )
        dialog.folder_tree.setCurrentItem(root.child(0))
        self.assertEqual(dialog.selected_folder_id(), "folder-1")
        self.assertTrue(dialog.confirm_button.isEnabled())
        self.assertFalse(hasattr(dialog, "new_folder_button"))
        dialog.deleteLater()

    def test_exam_publish_dialog_matches_exam_publish_page_sections(self):
        dialog = ExamPublishDialog(
            "期中考试", "计算机 1 班", "100", self.view
        )

        self.assertEqual(dialog.windowTitle(), "考试发布")
        self.assertEqual(dialog.paper_title, "期中考试")
        self.assertEqual(dialog.class_name, "计算机 1 班")
        self.assertEqual(dialog.full_score, 100)
        group_titles = {
            group.title() for group in dialog.findChildren(QGroupBox)
        }
        self.assertTrue({
            "发放对象",
            "开始时间",
            "截止时间",
            "考试限时",
            "限时提交",
            "限时进入",
            "防作弊设置",
            "PC端考试须知",
            "移动端考试须知",
            "作答要求",
            "题目设置",
            "交卷设置",
            "及格标准",
            "重做设置",
            "试卷设置",
            "督促设置",
            "评分设置",
            "生生互评",
        }.issubset(group_titles))
        self.assertEqual(dialog.duration_input.value(), 120)
        self.assertEqual(
            dialog.start_time_input.dateTime().secsTo(
                dialog.end_time_input.dateTime()
            ),
            120 * 60,
        )
        self.assertTrue(dialog.duration_input.isReadOnly())
        self.assertEqual(dialog.submit_limit_input.value(), 10)
        self.assertTrue(dialog.forbid_multiterminal_cb.isChecked())
        self.assertTrue(dialog.auto_submit_cb.isChecked())
        self.assertTrue(dialog.send_notice_cb.isChecked())
        self.assertTrue(dialog.advanced_panel.isHidden())
        self.assertFalse(
            hasattr(dialog, "score_rule_combo")
        )
        self.assertEqual(dialog.publish_button.text(), "发放")

        dialog.advanced_button.click()
        self.assertFalse(dialog.advanced_panel.isHidden())
        dialog.allow_retake_cb.setChecked(True)
        dialog.allow_view_answer_cb.setChecked(True)
        self.assertTrue(dialog.retake_count_input.isEnabled())
        self.assertTrue(dialog.answer_view_timing.isEnabled())

        dialog.start_later_radio.setChecked(True)
        start_time = QDateTime.fromString(
            "2026-11-09 09:00:00", "yyyy-MM-dd HH:mm:ss"
        )
        dialog.start_time_input.setDateTime(start_time)
        dialog.end_time_input.setDateTime(start_time.addSecs(90 * 60))
        self.assertEqual(dialog.duration_input.value(), 90)

        dialog.end_time_input.setDateTime(start_time.addSecs(-60))
        self.assertEqual(dialog.duration_input.value(), 0)
        dialog._on_publish_clicked()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertIn("至少相隔 1 分钟", dialog.status_label.text())

        dialog.end_time_input.setDateTime(start_time.addSecs(60 * 60))
        dialog._on_publish_clicked()
        self.assertNotEqual(dialog.result(), QDialog.DialogCode.Accepted)
        self.assertIn("缺少登录会话", dialog.status_label.text())
        dialog.deleteLater()

    def test_exam_publish_recipient_defaults_to_class_until_students_selected(self):
        dialog = ExamPublishDialog(
            "期中考试",
            "计算机 1 班",
            "100",
            self.view,
            session=Mock(),
            course_params={"courseid": "course-1", "cpi": "cpi-1"},
            class_id="class-1",
        )

        self.assertEqual(dialog.selected_student_ids, [])
        self.assertIn(
            "默认发放给当前班级全体",
            dialog.recipient_summary.text(),
        )
        self.assertTrue(dialog.choose_students_button.isEnabled())

        selected_student = {
            "person_id": "student-1",
            "name": "学生姓名",
            "alias_name": "学号",
        }
        with patch(
            "ui.dialogs.exam_publish_dialog.ExamPublishStudentSelectDialog"
        ) as select_dialog:
            select_dialog.return_value.exec.return_value = (
                QDialog.DialogCode.Accepted
            )
            select_dialog.return_value.selected_students = [
                selected_student
            ]
            dialog._choose_students()

        self.assertEqual(dialog.selected_student_ids, ["student-1"])
        self.assertIn("已选择 1 名学生", dialog.recipient_summary.text())
        dialog.deleteLater()

    def test_exam_publish_form_encodes_class_or_selected_students(self):
        dialog = ExamPublishDialog(
            "期中考试",
            "计算机 1 班",
            "100",
            self.view,
            session=Mock(),
            course_params={"courseid": "course-1", "cpi": "cpi-1"},
            class_id="123",
            paper_id="paper-1",
        )

        payload = dialog._build_publish_form_data()
        self.assertEqual(
            payload["publishObj"],
            '[{"classid":123,"publishType":0}]',
        )
        self.assertEqual(
            json.loads(payload["publishObj"]),
            [{"classid": 123, "publishType": 0}],
        )
        self.assertEqual(payload["makeup"], "0")
        self.assertGreater(int(payload["limitTime"]), 0        )
        self.assertEqual(payload["submitLimitTime"], "10")

    def test_exam_duration_updates_when_start_or_end_time_changes(self):
        dialog = ExamPublishDialog(
            "期中考试",
            "计算机 1 班",
            "100",
            self.view,
            session=Mock(),
            course_params={"courseid": "course-1", "cpi": "cpi-1"},
            class_id="123",
            paper_id="paper-1",
        )
        dialog.start_later_radio.setChecked(True)
        start_time = QDateTime.fromString(
            "2026-11-09 09:00:00", "yyyy-MM-dd HH:mm:ss"
        )
        end_time = QDateTime.fromString(
            "2026-11-09 11:00:00", "yyyy-MM-dd HH:mm:ss"
        )

        dialog.start_time_input.setDateTime(start_time)
        dialog.end_time_input.setDateTime(end_time)
        self.assertEqual(dialog.duration_input.value(), 120)

        dialog.end_time_input.setDateTime(end_time.addSecs(3600))
        self.assertEqual(dialog.duration_input.value(), 180)

        dialog.start_time_input.setDateTime(start_time.addSecs(1800))
        self.assertEqual(dialog.duration_input.value(), 150)
        self.assertEqual(
            dialog._build_publish_form_data()["limitTime"], "150"
        )
        dialog.deleteLater()

        dialog._selected_students = [{
            "person_id": "456",
            "name": "Student",
            "alias_name": "",
        }]
        payload = dialog._build_publish_form_data()
        self.assertEqual(
            json.loads(payload["publishObj"]),
            [{
                "classid": 123,
                "publishType": 1,
                "persons": [456],
                "groups": [],
            }],
        )
        dialog.deleteLater()

    def test_immediate_start_duration_uses_displayed_start_time(self):
        dialog = ExamPublishDialog(
            "期中考试",
            "计算机 1 班",
            "100",
            self.view,
            session=Mock(),
            course_params={"courseid": "course-1", "cpi": "cpi-1"},
            class_id="123",
            paper_id="paper-1",
        )
        start_time = QDateTime.fromString(
            dialog._format_datetime(
                dialog.start_time_input.dateTime()
            ),
            "yyyy-MM-dd HH:mm:ss",
        )
        dialog.start_time_input.setDateTime(start_time.addMSecs(500))
        end_time = start_time.addSecs(60)

        dialog.end_time_input.setDateTime(end_time)

        self.assertEqual(dialog.duration_input.value(), 1)
        payload = dialog._build_publish_form_data()
        self.assertEqual(
            payload["startTime"], dialog._format_datetime(start_time)
        )
        self.assertEqual(
            payload["endTime"], dialog._format_datetime(end_time)
        )
        self.assertEqual(payload["limitTime"], "1")
        dialog.deleteLater()

    def test_exam_publish_success_refreshes_the_library(self):
        self.view.get_class_name_callback = lambda: "计算机 1 班"
        self.view._refresh_current_paper_library = Mock()
        paper = SimpleNamespace(
            title="期中考试",
            paper_id="paper-1",
            question_count="10",
            total_score="100",
            difficulty="普通",
            creator="教师",
            publish_count="0",
            random_info="",
            is_folder=False,
        )
        self.view._on_exam_paper_library_loaded(
            0,
            {
                "items": [paper],
                "form_fields": {},
                "folder_path": [],
                "course_id": "course-1",
                "class_id": "class-1",
            },
        )
        publish_button = self.view.library_table.cellWidget(
            0, 6
        ).findChild(QPushButton)
        self.assertTrue(publish_button.isEnabled())

        with patch("ui.views.exam_view.ExamPublishDialog") as dialog_class:
            dialog_class.return_value.exec.return_value = (
                QDialog.DialogCode.Accepted
            )
            dialog_class.return_value.publish_succeeded = True
            publish_button.click()

        dialog_class.assert_called_once_with(
            "期中考试",
            "计算机 1 班",
            "100",
            self.view,
            session=None,
            course_params={},
            class_id="class-1",
            paper_id="paper-1",
        )
        self.view._refresh_current_paper_library.assert_called_once_with(
            "考试已发布，正在刷新列表..."
        )

    def test_copy_success_refreshes_the_current_listing(self):
        self.view._refresh_current_paper_library = Mock()
        self.view._copy_pending = True

        self.view._on_exam_paper_copy_completed(
            "paper-1",
            {
                "status": True,
                "msg": "复制成功",
                "newPaperId": "paper-copy",
            },
        )

        self.assertFalse(self.view._copy_pending)
        self.view._refresh_current_paper_library.assert_called_once_with(
            "复制成功，正在刷新列表..."
        )

    def test_copy_failure_is_shown_without_refreshing(self):
        self.view._refresh_current_paper_library = Mock()
        self.view._copy_pending = True

        self.view._on_exam_paper_copy_completed(
            "paper-1", {"status": False, "msg": "复制失败"}
        )

        self.assertFalse(self.view._copy_pending)
        self.assertEqual(
            self.view.library_status_label.text(), "试卷复制失败: 复制失败"
        )
        self.view._refresh_current_paper_library.assert_not_called()

    @patch(
        "ui.views.exam_view.themed_message_box",
        return_value=QMessageBox.StandardButton.No,
    )
    def test_delete_cancel_does_not_start_the_request(self, confirmation):
        initial_status = self.view.library_status_label.text()
        self.view._delete_exam_paper("paper-1", "示例试卷")

        self.assertFalse(self.view._delete_pending)
        self.assertEqual(
            self.view.library_status_label.text(), initial_status
        )
        confirmation.assert_called_once()

    def test_delete_success_refreshes_the_current_listing(self):
        self.view._refresh_current_paper_library = Mock()
        self.view._delete_pending = True

        self.view._on_exam_paper_delete_completed(
            "paper-1", {"status": True, "msg": "操作成功"}
        )

        self.assertFalse(self.view._delete_pending)
        self.view._refresh_current_paper_library.assert_called_once_with(
            "操作成功，正在刷新列表..."
        )

    def test_move_success_refreshes_the_current_listing(self):
        self.view._refresh_current_paper_library = Mock()
        self.view._move_pending = True

        self.view._on_exam_paper_move_completed(
            "paper-1", {"status": True, "msg": "移动成功"}
        )

        self.assertFalse(self.view._move_pending)
        self.view._refresh_current_paper_library.assert_called_once_with(
            "移动成功，正在刷新列表..."
        )


if __name__ == "__main__":
    unittest.main()
