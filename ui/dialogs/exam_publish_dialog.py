"""Native Qt layout for the exam publishing page."""

import html
import json

from PyQt6.QtCore import QDateTime, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QIntValidator
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QAbstractSpinBox,
    QDateTimeEdit,
    QDialog,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from core.apis.exam_paper_library_api import (
    fetch_exam_publish_students,
    publish_exam_paper,
)
from ui.theme import ThemePalette, apply_theme_stylesheet, bind_theme_tree


_PC_EXAM_NOTES = (
    "考试说明：\n"
    "1、离开或退出考试界面答题计时不停止，请不要中途离开考试界面。\n"
    "2、保持座位前的桌面干净，不要有与考试无关的内容。\n"
    "3、考试时间截止或答题时间结束，如果处于答题页面，将自动提交试卷。\n"
    "4、考试过程中如果出现页面卡死、题目空白情况，请尝试切换网络或退出重新进入考试。"
)

_MOBILE_EXAM_NOTES = (
    "考试说明：\n"
    "1、请不要中途离开考试界面，离开或退出考试界面会继续计时。\n"
    "2、请将手机调至免打扰模式，避免来电引起考试中断，确保手机有充足电量或接入电源。\n"
    "3、考试时间截止或答题时间结束，如果处于答题页面，将自动提交试卷。\n"
    "4、考试过程中如果出现页面卡死、题目空白情况，请尝试切换网络或退出重新进入考试。"
)


def _exam_publish_dialog_stylesheet(palette: ThemePalette) -> str:
    return f"""
        QDialog {{
            background-color: {palette.window_bg};
            color: {palette.text};
        }}
        QLabel, QGroupBox {{
            color: {palette.text};
        }}
        QGroupBox {{
            font-weight: bold;
            border: 1px solid {palette.border};
            border-radius: 8px;
            margin-top: 12px;
            padding-top: 14px;
        }}
        QLineEdit, QDateTimeEdit, QSpinBox, QComboBox, QTextEdit {{
            background-color: {palette.input_bg};
            color: {palette.text};
            border: 1px solid {palette.border};
            border-radius: 6px;
            padding: 6px 8px;
            min-height: 20px;
        }}
        QCheckBox, QRadioButton {{
            color: {palette.text};
            spacing: 8px;
        }}
        QPushButton {{
            background-color: {palette.accent};
            color: #ffffff;
            border: 1px solid {palette.accent};
            border-radius: 4px;
            padding: 8px 18px;
            font-weight: bold;
        }}
        QPushButton:hover {{
            background-color: {palette.accent_hover};
        }}
        QPushButton:disabled {{
            background-color: {palette.disabled_bg};
            color: {palette.disabled_text};
            border-color: {palette.border};
        }}
        QPushButton#cancelButton, QPushButton#advancedButton {{
            background-color: transparent;
            color: {palette.text};
            border-color: {palette.border};
        }}
        QPushButton#cancelButton:hover, QPushButton#advancedButton:hover {{
            background-color: {palette.hover_bg};
        }}
    """


class ExamPublishStudentsWorker(QThread):
    loaded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self, session, course_params, class_id, group_id=0, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.group_id = str(group_id or "0")

    def run(self):
        try:
            students = fetch_exam_publish_students(
                self.session,
                self.course_params,
                self.class_id,
                self.group_id,
            )
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.loaded.emit(students)


class ExamPublishWorker(QThread):
    loaded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(
        self,
        session,
        course_params,
        page_class_id,
        paper_id,
        score,
        form_data,
        parent=None,
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.page_class_id = str(page_class_id or "-1")
        self.paper_id = str(paper_id or "")
        self.score = str(score or "")
        self.form_data = dict(form_data or {})

    def run(self):
        try:
            result = publish_exam_paper(
                self.session,
                self.course_params,
                self.page_class_id,
                self.paper_id,
                self.score,
                self.form_data,
            )
        except Exception as exc:
            self.failed.emit(str(exc))
        else:
            self.loaded.emit(result)


class ExamPublishStudentSelectDialog(QDialog):
    def __init__(
        self,
        session,
        course_params,
        class_id,
        selected_student_ids=(),
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("选择学生")
        self.resize(520, 600)
        self.setMinimumSize(420, 400)
        self.setModal(True)
        self._selected_student_ids = {
            str(student_id) for student_id in selected_student_ids
        }
        self._loading = True
        self._worker = None
        apply_theme_stylesheet(self, _exam_publish_dialog_stylesheet)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText("搜索姓名或学号")
        self.search_input.textChanged.connect(self._filter_students)
        layout.addWidget(self.search_input)

        controls = QHBoxLayout()
        self.select_all_button = QPushButton("全选", self)
        self.clear_button = QPushButton("清空", self)
        self.select_all_button.clicked.connect(
            lambda: self._set_visible_checked(True)
        )
        self.clear_button.clicked.connect(
            lambda: self._set_visible_checked(False)
        )
        controls.addWidget(self.select_all_button)
        controls.addWidget(self.clear_button)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.student_list = QListWidget(self)
        self.student_list.itemChanged.connect(self._update_selection_count)
        layout.addWidget(self.student_list, 1)

        self.status_label = QLabel("正在获取学生列表...", self)
        layout.addWidget(self.status_label)
        self.selection_count_label = QLabel("已选择 0 人", self)
        layout.addWidget(self.selection_count_label)

        footer = QHBoxLayout()
        footer.addStretch(1)
        self.cancel_button = QPushButton("取消", self)
        self.cancel_button.setObjectName("cancelButton")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.reject)
        footer.addWidget(self.cancel_button)
        self.confirm_button = QPushButton("确定", self)
        self.confirm_button.setEnabled(False)
        self.confirm_button.clicked.connect(self.accept)
        footer.addWidget(self.confirm_button)
        layout.addLayout(footer)

        self.select_all_button.setEnabled(False)
        self.clear_button.setEnabled(False)
        self.search_input.setEnabled(False)
        self._worker = ExamPublishStudentsWorker(
            session, course_params, class_id, 0, self
        )
        self._worker.loaded.connect(self._on_students_loaded)
        self._worker.failed.connect(self._on_students_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()
        bind_theme_tree(self)

    @property
    def selected_students(self):
        students = []
        for row in range(self.student_list.count()):
            item = self.student_list.item(row)
            if item.checkState() == Qt.CheckState.Checked:
                students.append({
                    "person_id": str(
                        item.data(Qt.ItemDataRole.UserRole) or ""
                    ),
                    "name": str(
                        item.data(Qt.ItemDataRole.UserRole + 1) or ""
                    ),
                    "alias_name": str(
                        item.data(Qt.ItemDataRole.UserRole + 2) or ""
                    ),
                })
        return students

    def _on_students_loaded(self, students):
        self._loading = False
        self.student_list.blockSignals(True)
        for student in students:
            name = student["name"]
            alias_name = student["alias_name"]
            label = f"{name}（{alias_name}）" if alias_name else name
            item = QListWidgetItem(label)
            item.setData(
                Qt.ItemDataRole.UserRole, student["person_id"]
            )
            item.setData(Qt.ItemDataRole.UserRole + 1, name)
            item.setData(Qt.ItemDataRole.UserRole + 2, alias_name)
            item.setFlags(
                item.flags()
                | Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsSelectable
                | Qt.ItemFlag.ItemIsUserCheckable
            )
            item.setCheckState(
                Qt.CheckState.Checked
                if student["person_id"] in self._selected_student_ids
                else Qt.CheckState.Unchecked
            )
            self.student_list.addItem(item)
        self.student_list.blockSignals(False)
        self.status_label.setText(
            "暂无可选择学生" if not students else f"共 {len(students)} 名学生"
        )
        self.search_input.setEnabled(True)
        self.select_all_button.setEnabled(bool(students))
        self.clear_button.setEnabled(bool(students))
        self.cancel_button.setEnabled(True)
        self.confirm_button.setEnabled(True)
        self._update_selection_count()

    def _on_students_failed(self, message):
        self._loading = False
        self.status_label.setText(f"获取学生列表失败：{message}")
        self.cancel_button.setEnabled(True)

    def _on_worker_finished(self):
        worker = self.sender()
        if worker is self._worker:
            self._worker = None
            worker.deleteLater()

    def _filter_students(self, text):
        query = str(text or "").strip().casefold()
        for row in range(self.student_list.count()):
            item = self.student_list.item(row)
            searchable = " ".join(
                (
                    item.text(),
                    str(item.data(Qt.ItemDataRole.UserRole + 1) or ""),
                    str(item.data(Qt.ItemDataRole.UserRole + 2) or ""),
                )
            ).casefold()
            item.setHidden(bool(query) and query not in searchable)

    def _set_visible_checked(self, checked):
        state = (
            Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        )
        for row in range(self.student_list.count()):
            item = self.student_list.item(row)
            if not item.isHidden():
                item.setCheckState(state)

    def _update_selection_count(self, *_args):
        self.selection_count_label.setText(
            f"已选择 {len(self.selected_students)} 人"
        )

    def reject(self):
        if self._loading:
            return
        super().reject()

    def closeEvent(self, event):
        if self._loading:
            event.ignore()
            return
        super().closeEvent(event)


class ExamPublishDialog(QDialog):
    """Render the settings represented by the submitted exam-publish HTML."""

    def __init__(
        self,
        paper_title: str = "",
        class_name: str = "",
        full_score: str | float = "",
        parent=None,
        *,
        session=None,
        course_params=None,
        class_id="",
        paper_id="",
    ):
        super().__init__(parent)
        self.paper_title = str(paper_title or "").strip()
        self.class_name = str(class_name or "").strip()
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "").strip()
        self.paper_id = str(paper_id or "").strip()
        self._selected_students = []
        self._publish_worker = None
        self._publish_result = None
        self._publish_error = ""
        self.publish_succeeded = False
        try:
            parsed_score = float(full_score)
        except (TypeError, ValueError):
            parsed_score = 100.0
        self.full_score = parsed_score if parsed_score > 0 else 100.0
        self._setup_ui()

    def _add_group(self, layout, title):
        group = QGroupBox(title, self)
        group_layout = QVBoxLayout(group)
        group_layout.setContentsMargins(14, 18, 14, 12)
        group_layout.setSpacing(8)
        layout.addWidget(group)
        return group, group_layout

    def _add_check(self, layout, title, checked=False, parent=None):
        checkbox = QCheckBox(title, parent or self)
        checkbox.setChecked(checked)
        layout.addWidget(checkbox)
        return checkbox

    def _add_row(self, layout, *widgets):
        row = QHBoxLayout()
        row.setSpacing(8)
        for widget in widgets:
            row.addWidget(widget)
        row.addStretch(1)
        layout.addLayout(row)
        return row

    def _make_number(self, value=0, maximum=9999, suffix=""):
        field = QSpinBox(self)
        field.setRange(0, maximum)
        field.setValue(value)
        field.setSuffix(suffix)
        return field

    def _make_datetime(self, value):
        field = QDateTimeEdit(value, self)
        field.setCalendarPopup(True)
        field.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        return field

    def _setup_ui(self):
        self.setWindowTitle("考试发布")
        self.resize(860, 760)
        self.setMinimumSize(680, 560)
        self.setModal(True)
        apply_theme_stylesheet(self, _exam_publish_dialog_stylesheet)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        title_label = QLabel(
            f"发放设置：{self.paper_title or '未命名试卷'}", self
        )
        apply_theme_stylesheet(
            title_label,
            lambda palette: (
                f"font-size: 15px; font-weight: bold; color: {palette.text};"
            ),
        )
        layout.addWidget(title_label)

        summary_label = QLabel(
            f"满分：{self.full_score:g} 分", self
        )
        apply_theme_stylesheet(
            summary_label,
            lambda palette: f"color: {palette.accent_soft};",
        )
        layout.addWidget(summary_label)

        self.settings_search = QLineEdit(self)
        self.settings_search.setPlaceholderText("搜索设置项")
        layout.addWidget(self.settings_search)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        content = QWidget(scroll)
        self.content_layout = QVBoxLayout(content)
        self.content_layout.setContentsMargins(0, 0, 0, 0)
        self.content_layout.setSpacing(8)
        self._build_base_settings()
        self._build_advanced_settings()
        scroll.setWidget(content)
        layout.addWidget(scroll, 1)

        self.status_label = QLabel("", self)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.cancel_button = QPushButton("取消", self)
        self.cancel_button.setObjectName("cancelButton")
        self.cancel_button.clicked.connect(self.reject)
        buttons.addWidget(self.cancel_button)
        self.publish_button = QPushButton("发放", self)
        self.publish_button.clicked.connect(self._on_publish_clicked)
        buttons.addWidget(self.publish_button)
        layout.addLayout(buttons)
        bind_theme_tree(self)

    def _build_base_settings(self):
        default_start_time = QDateTime.currentDateTime()
        target_group, target_layout = self._add_group(
            self.content_layout, "发放对象"
        )
        self.choose_students_button = QPushButton(
            "选择学生", target_group
        )
        self.choose_students_button.setEnabled(
            self.session is not None and bool(self.class_id)
        )
        self.choose_students_button.clicked.connect(
            self._choose_students
        )
        default_target = "未选择学生，默认发放给当前班级全体"
        if self.class_name:
            default_target += f"（{self.class_name}）"
        self.recipient_summary = QLabel(default_target, target_group)
        self._add_row(
            target_layout,
            self.choose_students_button,
            self.recipient_summary,
        )

        start_group, start_layout = self._add_group(
            self.content_layout, "开始时间"
        )
        start_modes = QHBoxLayout()
        self.start_now_radio = QRadioButton("立即开始", start_group)
        self.start_later_radio = QRadioButton("定时开始", start_group)
        self.start_now_radio.setChecked(True)
        start_modes.addWidget(self.start_now_radio)
        start_modes.addWidget(self.start_later_radio)
        start_modes.addStretch(1)
        start_layout.addLayout(start_modes)
        self.start_time_input = self._make_datetime(
            default_start_time
        )
        self.start_time_input.setEnabled(False)
        start_layout.addWidget(self.start_time_input)
        self.start_later_radio.toggled.connect(
            self.start_time_input.setEnabled
        )
        self.start_later_radio.toggled.connect(
            self._update_exam_duration
        )
        self.start_time_input.dateTimeChanged.connect(
            self._update_exam_duration
        )

        end_group, end_layout = self._add_group(
            self.content_layout, "截止时间"
        )
        end_modes = QHBoxLayout()
        self.end_now_radio = QRadioButton("立即截止", end_group)
        self.end_later_radio = QRadioButton("定时截止", end_group)
        self.end_later_radio.setChecked(True)
        end_modes.addWidget(self.end_now_radio)
        end_modes.addWidget(self.end_later_radio)
        end_modes.addStretch(1)
        end_layout.addLayout(end_modes)
        self.end_time_input = self._make_datetime(
            default_start_time.addSecs(120 * 60)
        )
        self.end_time_input.setEnabled(True)
        end_layout.addWidget(self.end_time_input)
        self.end_later_radio.toggled.connect(
            self.end_time_input.setEnabled
        )
        self.end_later_radio.toggled.connect(
            self._update_exam_duration
        )
        self.end_time_input.dateTimeChanged.connect(
            self._update_exam_duration
        )

        duration_group, duration_layout = self._add_group(
            self.content_layout, "考试限时"
        )
        self.duration_input = self._make_number(
            value=0, maximum=999999, suffix=" 分钟"
        )
        self.duration_input.setSpecialValueText("无法计算")
        self.duration_input.setReadOnly(True)
        self.duration_input.setButtonSymbols(
            QAbstractSpinBox.ButtonSymbols.NoButtons
        )
        duration_layout.addWidget(self.duration_input)
        self._time_range_valid = False
        self._update_exam_duration()

        submit_group, submit_layout = self._add_group(
            self.content_layout, "限时提交"
        )
        self.submit_limit_cb = self._add_check(
            submit_layout, "启用限时提交", checked=True,
            parent=submit_group,
        )
        self.submit_limit_mode = QComboBox(submit_group)
        self.submit_limit_mode.addItems(["学生作答", "考试开始"])
        self.submit_limit_input = self._make_number(
            value=10, maximum=999, suffix=" 分钟后才可交卷"
        )
        self.submit_limit_mode.setEnabled(True)
        self.submit_limit_input.setEnabled(True)
        self._add_row(
            submit_layout,
            self.submit_limit_mode,
            self.submit_limit_input,
        )
        self.submit_limit_cb.toggled.connect(
            self.submit_limit_mode.setEnabled
        )
        self.submit_limit_cb.toggled.connect(
            self.submit_limit_input.setEnabled
        )

        entry_group, entry_layout = self._add_group(
            self.content_layout, "限时进入"
        )
        self.entry_limit_input = QLineEdit(entry_group)
        self.entry_limit_input.setValidator(QIntValidator(0, 999999, self))
        self.entry_limit_input.setPlaceholderText("不限制")
        self._add_row(
            entry_layout,
            self.entry_limit_input,
            QLabel("分钟后不允许参加考试", entry_group),
        )

        cheat_group, cheat_layout = self._add_group(
            self.content_layout, "防作弊设置"
        )
        self.random_sort_cb = self._add_check(
            cheat_layout, "题目乱序"
        )
        self.random_options_cb = self._add_check(
            cheat_layout, "选项乱序"
        )
        self.forbid_multiterminal_cb = self._add_check(
            cheat_layout, "禁止学生多终端考试", checked=True
        )
        self.snapshot_monitor_cb = self._add_check(
            cheat_layout, "考试过程中在线监考（抓拍监控）"
        )
        self.switch_screen_cb = self._add_check(
            cheat_layout, "考试过程中切屏控制"
        )
        self.switch_screen_limit_input = self._make_number(
            suffix=" 次后系统强制收卷"
        )
        self._add_row(
            cheat_layout,
            QLabel("学生离开作答页面", cheat_group),
            self.switch_screen_limit_input,
        )
        self.client_exam_cb = self._add_check(
            cheat_layout, "限制考试终端"
        )
        self.client_exam_combo = QComboBox(cheat_group)
        self.client_exam_combo.addItems(
            ["手机APP", "电脑考试客户端", "手机APP或电脑考试客户端"]
        )
        self._add_row(cheat_layout, QLabel("只允许", cheat_group),
                      self.client_exam_combo, QLabel("考试", cheat_group))
        self.client_exam_combo.setEnabled(False)
        self.client_exam_cb.toggled.connect(self.client_exam_combo.setEnabled)
        self.forbid_lowversion_cb = self._add_check(
            cheat_layout, "禁止学生使用低版本手机APP考试"
        )

        self._add_notes_group("PC端考试须知", _PC_EXAM_NOTES)
        self._add_notes_group("移动端考试须知", _MOBILE_EXAM_NOTES)

        answer_group, answer_layout = self._add_group(
            self.content_layout, "作答要求"
        )
        prep_row = QHBoxLayout()
        self.preparation_time_cb = self._add_check(
            prep_row, "考前"
        )
        self.preparation_time_input = self._make_number(
            value=5, maximum=30, suffix=" 分钟可以进行考前准备"
        )
        prep_row.addWidget(self.preparation_time_input)
        prep_row.addStretch(1)
        answer_layout.addLayout(prep_row)
        upload_label = QLabel("学生作答支持上传附件类型", answer_group)
        answer_layout.addWidget(upload_label)
        self.allow_photo_video_cb = self._add_check(
            answer_layout, "拍照/录像", checked=True
        )
        self.allow_recording_cb = self._add_check(
            answer_layout, "录音", checked=True
        )
        self.allow_upload_cb = self._add_check(
            answer_layout, "上传附件"
        )

    @property
    def selected_student_ids(self):
        return [
            student["person_id"] for student in self._selected_students
        ]

    def _choose_students(self):
        if self.session is None or not self.class_id:
            self.status_label.setText("缺少登录会话或班级参数，无法获取学生")
            self.status_label.show()
            return

        dialog = ExamPublishStudentSelectDialog(
            self.session,
            self.course_params,
            self.class_id,
            self.selected_student_ids,
            self,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        self._selected_students = dialog.selected_students
        if not self._selected_students:
            summary = "未选择学生，默认发放给当前班级全体"
            if self.class_name:
                summary += f"（{self.class_name}）"
        else:
            names = [
                student["name"] for student in self._selected_students[:3]
            ]
            summary = (
                f"已选择 {len(self._selected_students)} 名学生："
                f"{'、'.join(names)}"
            )
            if len(self._selected_students) > len(names):
                summary += "…"
        self.recipient_summary.setText(summary)

    def _add_notes_group(self, title, text):
        group, group_layout = self._add_group(self.content_layout, title)
        notes = QTextEdit(group)
        notes.setPlainText(text)
        notes.setMinimumHeight(100)
        group_layout.addWidget(notes)
        setattr(self, "pc_notes_input" if title.startswith("PC") else
                "mobile_notes_input", notes)

    def _build_advanced_settings(self):
        self.advanced_button = QPushButton("高级设置  ▸", self)
        self.advanced_button.setObjectName("advancedButton")
        self.advanced_button.setCheckable(True)
        self.content_layout.addWidget(self.advanced_button)
        self.advanced_panel = QWidget(self)
        self.advanced_layout = QVBoxLayout(self.advanced_panel)
        self.advanced_layout.setContentsMargins(0, 0, 0, 0)
        self.advanced_layout.setSpacing(8)
        self.advanced_panel.hide()
        self.content_layout.addWidget(self.advanced_panel)
        self.advanced_button.toggled.connect(self._toggle_advanced_settings)

        question_group, question_layout = self._add_group(
            self.advanced_layout, "题目设置"
        )
        self.random_select_cb = self._add_check(
            question_layout, "随机抽题"
        )
        self.random_count_input = self._make_number(value=1, maximum=9999)
        self.random_count_input.setEnabled(False)
        self.random_select_cb.toggled.connect(
            self.random_count_input.setEnabled
        )
        self._add_row(
            question_layout,
            QLabel("在全部题目中抽题", question_group),
            self.random_count_input,
            QLabel("道", question_group),
        )
        self.question_type_random_cb = self._add_check(
            question_layout, "按题型抽题"
        )

        submit_group, submit_layout = self._add_group(
            self.advanced_layout, "交卷设置"
        )
        self.auto_submit_cb = self._add_check(
            submit_layout, "考试到达截止时间后自动提交",
            checked=True, parent=submit_group,
        )

        pass_group, pass_layout = self._add_group(
            self.advanced_layout, "及格标准"
        )
        self.passing_standard_input = self._make_number(
            maximum=max(1, int(self.full_score)), suffix=" 分"
        )
        self.passing_standard_input.setSpecialValueText("未设置")
        pass_layout.addWidget(self.passing_standard_input)

        retake_group, retake_layout = self._add_group(
            self.advanced_layout, "重做设置"
        )
        self.allow_retake_cb = self._add_check(
            retake_layout, "允许学生重考"
        )
        self.retake_count_input = self._make_number(
            maximum=999, suffix=" 次"
        )
        self.retake_count_input.setEnabled(False)
        self.allow_retake_cb.toggled.connect(
            self.retake_count_input.setEnabled
        )
        self._add_row(retake_layout, self.retake_count_input)
        self.retake_below_pass_cb = self._add_check(
            retake_layout, "未达到及格标准才允许重考"
        )
        self.retake_score_type = QComboBox(retake_group)
        self.retake_score_type.addItems(["考试成绩", "综合成绩"])
        self.retake_score_type.setEnabled(False)
        self.retake_below_pass_cb.toggled.connect(
            self.retake_score_type.setEnabled
        )
        self._add_row(
            retake_layout,
            QLabel("学生", retake_group),
            self.retake_score_type,
        )
        self.retake_keep_score_cb = self._add_check(
            retake_layout,
            "被打回重考后未交卷，按被打回前成绩作为最终成绩",
        )

        paper_group, paper_layout = self._add_group(
            self.advanced_layout, "试卷设置"
        )
        self.allow_view_paper_cb = self._add_check(
            paper_layout, "允许学生考后查看试卷"
        )
        self.allow_view_paper_client_cb = self._add_check(
            paper_layout, "只允许学生在电脑考试客户端查看试卷"
        )
        self.allow_view_paper_client_cb.setEnabled(False)
        self.allow_view_paper_cb.toggled.connect(
            self.allow_view_paper_client_cb.setEnabled
        )
        self.allow_view_answer_cb = self._add_check(
            paper_layout, "允许查看答案"
        )
        self.answer_view_timing = QComboBox(paper_group)
        self.answer_view_timing.addItems(["学生提交后", "考试截止后"])
        self.answer_view_timing.setEnabled(False)
        self.allow_view_answer_cb.toggled.connect(
            self.answer_view_timing.setEnabled
        )
        self._add_row(paper_layout, self.answer_view_timing)
        self.allow_view_correctness_cb = self._add_check(
            paper_layout, "允许学生查看题目对错"
        )
        self.allow_score_cb = self._add_check(
            paper_layout, "允许学生查看分数"
        )
        self.allow_type_score_cb = self._add_check(
            paper_layout, "允许学生查看题型分数"
        )
        self.allow_objective_score_cb = self._add_check(
            paper_layout, "未批阅时，学生可查看客观题分数"
        )
        self.allow_exam_grade_cb = self._add_check(
            paper_layout, "允许学生查看考试等级"
        )
        self.show_rank_cb = self._add_check(
            paper_layout, "允许学生查看排名"
        )
        self.exam_tips_cb = self._add_check(
            paper_layout, "学生考试完成后展示提示信息"
        )
        self.exam_tips_input = QTextEdit(paper_group)
        self.exam_tips_input.setPlaceholderText("请输入提示信息")
        self.exam_tips_input.setMaximumHeight(80)
        self.exam_tips_input.setEnabled(False)
        self.exam_tips_cb.toggled.connect(self.exam_tips_input.setEnabled)
        paper_layout.addWidget(self.exam_tips_input)

        notice_group, notice_layout = self._add_group(
            self.advanced_layout, "督促设置"
        )
        self.send_notice_cb = self._add_check(
            notice_layout, "发送通知提醒", checked=True
        )
        notice_modes = QHBoxLayout()
        self.notice_now_radio = QRadioButton("立即发放", notice_group)
        self.notice_scheduled_radio = QRadioButton("定时发放", notice_group)
        self.notice_now_radio.setChecked(True)
        notice_modes.addWidget(self.notice_now_radio)
        notice_modes.addWidget(self.notice_scheduled_radio)
        notice_modes.addStretch(1)
        notice_layout.addLayout(notice_modes)
        self.scheduled_notice_input = self._make_datetime(
            QDateTime.currentDateTime()
        )
        self.scheduled_notice_input.setEnabled(False)
        notice_layout.addWidget(self.scheduled_notice_input)
        self.notice_scheduled_radio.toggled.connect(
            self.scheduled_notice_input.setEnabled
        )
        self.notice_message_input = QTextEdit(notice_group)
        self.notice_message_input.setMaximumHeight(80)
        self.notice_message_input.setEnabled(True)
        notice_layout.addWidget(self.notice_message_input)
        self.end_notice_cb = self._add_check(
            notice_layout, "考试结束前通知未交学生"
        )
        self.end_notice_hours_input = self._make_number(
            maximum=999, suffix=" 小时"
        )
        self.end_notice_minutes_input = self._make_number(
            maximum=59, suffix=" 分钟"
        )
        self.end_notice_hours_input.setEnabled(False)
        self.end_notice_minutes_input.setEnabled(False)
        self.end_notice_cb.toggled.connect(
            self.end_notice_hours_input.setEnabled
        )
        self.end_notice_cb.toggled.connect(
            self.end_notice_minutes_input.setEnabled
        )
        self._add_row(
            notice_layout,
            QLabel("考试结束前", notice_group),
            self.end_notice_hours_input,
            self.end_notice_minutes_input,
            QLabel("发通知提醒未交学生参加考试", notice_group),
        )

        requirements_group, requirements_layout = self._add_group(
            self.advanced_layout, "作答要求"
        )
        self.finish_standard_cb = self._add_check(
            requirements_layout, "完成任务点后允许考试"
        )
        self.finish_standard_input = self._make_number(
            maximum=100, suffix=" %"
        )
        self.finish_standard_input.setEnabled(False)
        self.finish_standard_cb.toggled.connect(
            self.finish_standard_input.setEnabled
        )
        self._add_row(requirements_layout, self.finish_standard_input)
        self.comprehensive_score_cb = self._add_check(
            requirements_layout, "综合成绩达到指定分数以上允许考试"
        )
        self.comprehensive_score_input = self._make_number(
            maximum=999, suffix=" 分"
        )
        self.comprehensive_score_input.setEnabled(False)
        self.comprehensive_score_cb.toggled.connect(
            self.comprehensive_score_input.setEnabled
        )
        self._add_row(requirements_layout, self.comprehensive_score_input)
        self.forbid_preview_cb = self._add_check(
            requirements_layout, "学生作答不允许整卷预览"
        )
        self.forbid_download_cb = self._add_check(
            requirements_layout, "学生作答不允许下载题干附件"
        )
        self.forbid_copy_cb = self._add_check(
            requirements_layout, "学生作答不允许复制题干", checked=True
        )
        self.forbid_paste_cb = self._add_check(
            requirements_layout, "学生作答不允许粘贴答案", checked=True
        )
        self.forbid_audio_title_cb = self._add_check(
            requirements_layout, "学生作答不允许查看音频附件标题"
        )
        self.allow_calculator_cb = self._add_check(
            requirements_layout, "学生作答允许使用计算器"
        )
        self.allow_scratch_paper_cb = self._add_check(
            requirements_layout, "学生作答允许使用草稿纸"
        )
        self.exam_code_cb = self._add_check(
            requirements_layout, "发放考试生成考试码"
        )
        self.exam_code_expiry_input = self._make_datetime(
            QDateTime.currentDateTime().addDays(1)
        )
        self.exam_code_expiry_input.setEnabled(False)
        self.exam_code_cb.toggled.connect(
            self.exam_code_expiry_input.setEnabled
        )
        self._add_row(
            requirements_layout,
            QLabel("考试码有效期至", requirements_group),
            self.exam_code_expiry_input,
        )
        self.require_exam_code_cb = self._add_check(
            requirements_layout, "领取试卷需要考试码"
        )
        self.allow_ip_cb = self._add_check(
            requirements_layout, "只允许指定 IP 参加考试"
        )
        self.allow_ip_input = QLineEdit(requirements_group)
        self.allow_ip_input.setPlaceholderText("127.0.0.1; 219.62.0.1")
        self.allow_ip_input.setEnabled(False)
        self.allow_ip_cb.toggled.connect(self.allow_ip_input.setEnabled)
        requirements_layout.addWidget(self.allow_ip_input)
        self.allow_wechat_cb = self._add_check(
            requirements_layout, "允许学生通过微信端作答"
        )
        self.exam_commitment_cb = self._add_check(
            requirements_layout, "学生作答考试需填写考试承诺书"
        )

        scoring_group, scoring_layout = self._add_group(
            self.advanced_layout, "评分设置"
        )
        self.ai_review_cb = self._add_check(
            scoring_layout, "开启 AI 批阅"
        )
        self.blank_subjective_cb = self._add_check(
            scoring_layout, "填空题、分录题、资料题等填空类型设为主观题"
        )
        self.ignore_case_cb = self._add_check(
            scoring_layout, "填空题答案不区分大小写"
        )
        self.ignore_symbol_cb = self._add_check(
            scoring_layout, "填空题答案忽略符号"
        )
        self.multi_half_score_cb = self._add_check(
            scoring_layout, "多选题未选全时计分"
        )
        self.multi_score_ratio = QComboBox(scoring_group)
        self.multi_score_ratio.addItems(["得一半分", "得指定比例分数"])
        self.multi_score_ratio.setEnabled(False)
        self.multi_half_score_cb.toggled.connect(
            self.multi_score_ratio.setEnabled
        )
        self._add_row(scoring_layout, self.multi_score_ratio)
        self.answer_empty_zero_cb = self._add_check(
            scoring_layout,
            "简答类题目答案为空时，系统判 0 分",
        )

        peer_group, peer_layout = self._add_group(
            self.advanced_layout, "生生互评"
        )
        self.peer_review_cb = self._add_check(
            peer_layout, "开启生生互评"
        )
        self.peer_review_standard = QTextEdit(peer_group)
        self.peer_review_standard.setPlaceholderText("请输入互评指标")
        self.peer_review_standard.setMaximumHeight(80)
        self.peer_review_start = self._make_datetime(
            QDateTime.currentDateTime()
        )
        self.peer_review_end = self._make_datetime(
            QDateTime.currentDateTime().addDays(1)
        )
        self.peer_review_count = self._make_number(maximum=9, suffix=" 份考试")
        self.peer_review_standard.setEnabled(False)
        self.peer_review_start.setEnabled(False)
        self.peer_review_end.setEnabled(False)
        self.peer_review_count.setEnabled(False)
        self.peer_review_cb.toggled.connect(
            self.peer_review_standard.setEnabled
        )
        self.peer_review_cb.toggled.connect(self.peer_review_start.setEnabled)
        self.peer_review_cb.toggled.connect(self.peer_review_end.setEnabled)
        self.peer_review_cb.toggled.connect(self.peer_review_count.setEnabled)
        peer_layout.addWidget(self.peer_review_standard)
        self._add_row(
            peer_layout,
            QLabel("互评时间", peer_group),
            self.peer_review_start,
            self.peer_review_end,
        )
        self._add_row(
            peer_layout,
            QLabel("每人批阅", peer_group),
            self.peer_review_count,
        )
        self.peer_review_download_cb = self._add_check(
            peer_layout, "允许学生下载附件"
        )
        self.peer_review_download_cb.setEnabled(False)
        self.peer_review_cb.toggled.connect(
            self.peer_review_download_cb.setEnabled
        )

    def _toggle_advanced_settings(self, expanded):
        self.advanced_panel.setVisible(expanded)
        self.advanced_button.setText(
            "高级设置  ▾" if expanded else "高级设置  ▸"
        )

    def _exam_time_range(self):
        now = self._whole_seconds(QDateTime.currentDateTime())
        start_time = self._whole_seconds(
            self.start_time_input.dateTime()
        )
        end_time = (
            self._whole_seconds(self.end_time_input.dateTime())
            if self.end_later_radio.isChecked()
            else now
        )
        if (
            self.start_now_radio.isChecked()
            and not self.end_later_radio.isChecked()
        ):
            start_time = now
        return start_time, end_time

    def _update_exam_duration(self, *_args):
        start_time, end_time = self._exam_time_range()
        total_minutes = start_time.secsTo(end_time) // 60
        self._time_range_valid = total_minutes >= 1
        self.duration_input.setValue(
            max(0, min(total_minutes, self.duration_input.maximum()))
        )

    @staticmethod
    def _whole_seconds(value):
        return QDateTime.fromString(
            value.toString("yyyy-MM-dd HH:mm:ss"),
            "yyyy-MM-dd HH:mm:ss",
        )

    @staticmethod
    def _checked(value):
        return "1" if value else "0"

    @staticmethod
    def _format_datetime(value):
        return value.toString("yyyy-MM-dd HH:mm:ss")

    @staticmethod
    def _notes_html(value):
        text = html.escape(str(value or "").strip()).replace("\n", "<br/>")
        return f"<p>{text}</p>" if text else ""

    def _build_publish_form_data(self):
        try:
            class_id = int(self.class_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("班级 ID 无效，无法发布") from exc

        publish_target = {
            "classid": class_id,
            "publishType": 1 if self._selected_students else 0,
        }
        if self._selected_students:
            try:
                publish_target["persons"] = [
                    int(student["person_id"])
                    for student in self._selected_students
                ]
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError("所选学生 ID 无效，无法发布") from exc
            publish_target["groups"] = []

        start_time, end_time = self._exam_time_range()
        if (
            self.multi_half_score_cb.isChecked()
            and self.multi_score_ratio.currentIndex() == 1
        ):
            raise ValueError(
                "指定比例计分尚未设置比例，请选择“得一半分数”或关闭该选项"
            )
        if self.allow_ip_cb.isChecked() and not self.allow_ip_input.text().strip():
            raise ValueError("启用指定 IP 限制时请填写 IP 地址")

        scheduled_notice_time = "0"
        notice_mode = "0"
        if self.notice_scheduled_radio.isChecked():
            notice_mode = "2"
            scheduled_notice_time = str(
                self.scheduled_notice_input.dateTime().toMSecsSinceEpoch()
            )
            if self.scheduled_notice_input.dateTime() >= start_time:
                raise ValueError("定时通知时间必须早于考试开始时间")
        elif self.send_notice_cb.isChecked():
            notice_mode = "1"

        notice_text = self.notice_message_input.toPlainText().strip()
        if not notice_text and self.send_notice_cb.isChecked():
            notice_text = (
                f"试卷名称：{self.paper_title}\n"
                f"考试时间：{self._format_datetime(start_time)} 至 "
                f"{self._format_datetime(end_time)}\n"
                f"答题时长：{self.duration_input.value()}分钟"
            )

        multi_half_score = "0"
        if self.multi_half_score_cb.isChecked():
            multi_half_score = "1"

        form_data = {
            "publishObj": json.dumps(
                [publish_target], ensure_ascii=False, separators=(",", ":")
            ),
            "makeup": "0",
            "startTime": self._format_datetime(start_time),
            "endTime": self._format_datetime(end_time),
            "limitTime": str(self.duration_input.value()),
            "blankobj": "1",
            "completionIngoreCase": self._checked(
                self.ignore_case_cb.isChecked()
            ),
            "blankIgnoreComma": self._checked(
                self.ignore_symbol_cb.isChecked()
            ),
            "multiHalfScore": multi_half_score,
            "passingStandard": (
                str(self.passing_standard_input.value())
                if self.passing_standard_input.value() > 0 else ""
            ),
            "retestNum": (
                str(self.retake_count_input.value())
                if self.allow_retake_cb.isChecked() else "0"
            ),
            "allowLookpaper": self._checked(
                self.allow_view_paper_cb.isChecked()
            ),
            "allowAnswer": (
                str(self.answer_view_timing.currentIndex() + 1)
                if self.allow_view_answer_cb.isChecked() else "0"
            ),
            "allowScore": self._checked(self.allow_score_cb.isChecked()),
            "allowViewRightwrong": self._checked(
                self.allow_view_correctness_cb.isChecked()
            ),
            "allowPaste": self._checked(
                not self.forbid_paste_cb.isChecked()
            ),
            "phoneUploadable": self._checked(
                self.allow_upload_cb.isChecked()
            ),
            "forbidCloudFile": "0",
            "forbidPhonePhoto": self._checked(
                not self.allow_photo_video_cb.isChecked()
            ),
            "forbidPhoneRecording": self._checked(
                not self.allow_recording_cb.isChecked()
            ),
            "finishStandard": (
                str(self.finish_standard_input.value())
                if self.finish_standard_cb.isChecked() else "0"
            ),
            "videoDurationLimit": "0",
            "workCountLimit": "0",
            "submitLimitTimeMode": str(self.submit_limit_mode.currentIndex()),
            "submitLimitTime": (
                str(self.submit_limit_input.value())
                if self.submit_limit_cb.isChecked() else "0"
            ),
            "entryLimitTime": self.entry_limit_input.text().strip(),
            "identifyCode": self._checked(
                self.require_exam_code_cb.isChecked()
            ),
            "examCode": self._checked(self.exam_code_cb.isChecked()),
            "examCodeExpiredTime": (
                self._format_datetime(self.exam_code_expiry_input.dateTime())
                if self.exam_code_cb.isChecked() else "0"
            ),
            "clientExam": (
                str(self.client_exam_combo.currentIndex() + 1)
                if self.client_exam_cb.isChecked() else "0"
            ),
            "examNotes": self._notes_html(
                self.mobile_notes_input.toPlainText()
            ),
            "pcExamNotes": self._notes_html(
                self.pc_notes_input.toPlainText()
            ),
            "showRank": self._checked(self.show_rank_cb.isChecked()),
            "randomSort": self._checked(self.random_sort_cb.isChecked()),
            "randomOptions": self._checked(
                self.random_options_cb.isChecked()
            ),
            "randomNum": (
                str(self.random_count_input.value())
                if self.random_select_cb.isChecked() else "0"
            ),
            "switchScreenNumberLimit": (
                str(self.switch_screen_limit_input.value())
                if self.switch_screen_cb.isChecked() else "0"
            ),
            "switchScreenThresholdTime": "0",
            "forbidMultiterminal": self._checked(
                self.forbid_multiterminal_cb.isChecked()
            ),
            "terminalFeatureVerify": "0",
            "terminalUnlockWay": "1",
            "randomDifferPaper": "0",
            "examInform": notice_mode,
            "scheduledInformTime": scheduled_notice_time,
            "examNotice": notice_text if self.send_notice_cb.isChecked() else "",
            "endNoticeTime": (
                str(self.end_notice_hours_input.value())
                if self.end_notice_cb.isChecked() else "0"
            ),
            "endNoticeTimeMinute": (
                str(self.end_notice_minutes_input.value())
                if self.end_notice_cb.isChecked() else "0"
            ),
            "evaluation": self._checked(self.peer_review_cb.isChecked()),
            "evaluationNum": (
                str(self.peer_review_count.value())
                if self.peer_review_cb.isChecked() else "0"
            ),
            "evaluationStandard": (
                self.peer_review_standard.toPlainText().strip()
                if self.peer_review_cb.isChecked() else ""
            ),
            "evaluationStartTime": (
                self._format_datetime(self.peer_review_start.dateTime())
                if self.peer_review_cb.isChecked() else ""
            ),
            "evaluationEndTime": (
                self._format_datetime(self.peer_review_end.dateTime())
                if self.peer_review_cb.isChecked() else ""
            ),
            "teacherMarkScore": "0",
            "studentMarkScore": "0",
            "evalPartakeScore": "0",
            "removeMaxMinScore": "0",
            "anonymousSubmitter": "0",
            "anonymousMarker": "0",
            "allowIp": (
                self.allow_ip_input.text().strip().replace("；", ";")
                if self.allow_ip_cb.isChecked() else ""
            ),
            "viewTypeScore": self._checked(
                self.allow_type_score_cb.isChecked()
            ),
            "allowLookObjScore": self._checked(
                self.allow_objective_score_cb.isChecked()
            ),
            "scoreStandard": (
                str(self.retake_score_type.currentIndex())
                if self.allow_retake_cb.isChecked() else "0"
            ),
            "expiredAutoSubmit": self._checked(
                self.auto_submit_cb.isChecked()
            ),
            "switchScreenControl": self._checked(
                self.switch_screen_cb.isChecked()
            ),
            "snapshotMonitor": self._checked(
                self.snapshot_monitor_cb.isChecked()
            ),
            "snapshotInterval": "0",
            "notAllowExit": "1",
            "pcclientSwitchout": "0",
            "keepLastAnswer": self._checked(
                self.retake_keep_score_cb.isChecked()
            ),
            "allowAnswerBack": "1",
            "allowDownloadAttachment": self._checked(
                not self.forbid_download_cb.isChecked()
            ),
            "allowCopy": self._checked(not self.forbid_copy_cb.isChecked()),
            "examTips": (
                self.exam_tips_input.toPlainText().strip()
                if self.exam_tips_cb.isChecked() else ""
            ),
            "limitTimeType": "0",
            "questypeLimitTime": "",
            "screenAbnormalNumberLimit": "0",
            "screenshotNumberLimit": "0",
            "forbidAttachmentTitle": self._checked(
                self.forbid_audio_title_cb.isChecked()
            ),
            "allowCalculator": self._checked(
                self.allow_calculator_cb.isChecked()
            ),
            "allowLookExamGrade": self._checked(
                self.allow_exam_grade_cb.isChecked()
            ),
            "examGrade": "",
            "examPreparationTime": (
                str(self.preparation_time_input.value())
                if self.preparation_time_cb.isChecked() else "0"
            ),
            "webSnapshotMonitor": "0",
            "faceRecognitionCompare": "0",
            "blowPassingstandardRetest": self._checked(
                self.retake_below_pass_cb.isChecked()
            ),
            "blowPassingstandardRetestType": str(
                self.retake_score_type.currentIndex()
            ),
            "allowWechatAnswer": self._checked(
                self.allow_wechat_cb.isChecked()
            ),
            "examCommitment": self._checked(
                self.exam_commitment_cb.isChecked()
            ),
            "commitmentUrl": "",
            "retestKeepscore": self._checked(
                self.retake_keep_score_cb.isChecked()
            ),
            "randomQuestiontypeNum": "",
            "randomType": self._checked(
                self.random_select_cb.isChecked()
                and self.question_type_random_cb.isChecked()
            ),
            "sortAvgScore": "0",
            "allowLookpaperMode": self._checked(
                self.allow_view_paper_client_cb.isChecked()
            ),
            "comprehensiveScoreStandard": (
                str(self.comprehensive_score_input.value())
                if self.comprehensive_score_cb.isChecked() else "0"
            ),
            "retestRandomType": "0",
            "forbidInputText": "0",
            "multiScoreRatio": "0",
            "evalForbidDownloadAttach": self._checked(
                self.peer_review_download_cb.isChecked()
            ),
            "finishStandardIntervalTime": "0",
            "offlineExam": "0",
            "forbidLowversionEnter": self._checked(
                self.forbid_lowversion_cb.isChecked()
            ),
            "forbidAnswerPreview": self._checked(
                self.forbid_preview_cb.isChecked()
            ),
            "scancodeEnterexam": "0",
            "groupLimitTimeType": "0",
            "groupLimitTime": "",
            "groupScreenCut": "",
            "forbidGroupAnswerBack": "0",
            "customInputMethod": "0",
            "screenshotOccupancyNumberLimit": "0",
            "aiReview": self._checked(self.ai_review_cb.isChecked()),
            "aiAutoMark": "0",
            "aiReviewType": "",
            "answerEmptyIsObj": self._checked(
                self.answer_empty_zero_cb.isChecked()
            ),
            "allowScratchPaper": self._checked(
                self.allow_scratch_paper_cb.isChecked()
            ),
            "reviewByBlank": self._checked(
                self.blank_subjective_cb.isChecked()
            ),
            "screenMonitor": "0",
            "monitorFaceRecognition": "1",
            "secondDeviceLive": "0",
            "liveInterruptSubmit": "0",
            "forbidAppeal": "0",
            "permissionPassword": "",
            "permissionUuid": "",
        }
        return form_data

    def _on_publish_clicked(self):
        self._update_exam_duration()
        if not self._time_range_valid:
            self.status_label.setText(
                "考试截止时间必须晚于开始时间且至少相隔 1 分钟"
            )
            self.status_label.show()
            self.end_time_input.setFocus()
            return
        if self.session is None or not self.paper_id:
            self.status_label.setText("缺少登录会话或试卷 ID，无法发布")
            self.status_label.show()
            return
        try:
            form_data = self._build_publish_form_data()
        except ValueError as exc:
            self.status_label.setText(str(exc))
            self.status_label.show()
            return

        self.status_label.setText("正在发布考试...")
        self.status_label.show()
        self.publish_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        self._publish_result = None
        self._publish_error = ""
        self._publish_worker = ExamPublishWorker(
            self.session,
            self.course_params,
            "-1",
            self.paper_id,
            self.full_score,
            form_data,
            self,
        )
        self._publish_worker.loaded.connect(self._on_publish_loaded)
        self._publish_worker.failed.connect(self._on_publish_failed)
        self._publish_worker.finished.connect(
            self._on_publish_worker_finished
        )
        self._publish_worker.start()

    def _on_publish_loaded(self, result):
        self._publish_result = result

    def _on_publish_failed(self, message):
        self._publish_error = str(message or "未知错误")

    def _on_publish_worker_finished(self):
        worker = self.sender()
        if worker is not self._publish_worker:
            return
        self._publish_worker = None
        worker.deleteLater()

        if self._publish_error:
            self.status_label.setText(f"试卷发布失败：{self._publish_error}")
        elif not self._publish_result:
            self.status_label.setText("试卷发布失败：接口没有返回结果")
        elif self._publish_result["status"] == "success":
            self.publish_succeeded = True
            self.accept()
            return
        elif self._publish_result["status"] == "repeatSend":
            message = self._publish_result.get("msg") or ""
            self.status_label.setText(f"该试卷已经发送过{message}")
        elif self._publish_result["status"] == "permissionPasswordRequired":
            self.status_label.setText(
                "发布需要权限密码，当前弹窗暂不支持该验证"
            )
        else:
            message = self._publish_result.get("msg") or "未知错误"
            self.status_label.setText(f"试卷发布失败：{message}")

        self.publish_button.setEnabled(True)
        self.cancel_button.setEnabled(True)
        self.status_label.show()

    def reject(self):
        if self._publish_worker and self._publish_worker.isRunning():
            return
        super().reject()

    def closeEvent(self, event):
        if self._publish_worker and self._publish_worker.isRunning():
            event.ignore()
            return
        super().closeEvent(event)
