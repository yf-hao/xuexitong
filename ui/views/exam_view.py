import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup
from PyQt6.QtCore import (
    QByteArray, QEvent, QRect, Qt, QThread, QTimer, pyqtSignal,
)
from PyQt6.QtGui import QColor, QIcon, QPainter, QPalette, QPixmap
from PyQt6.QtSvg import QSvgRenderer
from PyQt6.QtWidgets import (
    QAbstractItemView, QDialog, QHeaderView, QHBoxLayout, QLabel,
    QPushButton, QMenu, QMessageBox, QStyle, QStyledItemDelegate,
    QLineEdit, QTableWidget, QTableWidgetItem, QTabWidget, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from core.apis.exam_paper_library_api import (
    copy_exam_paper, delete_exam_paper, fetch_exam_paper_folders,
    fetch_exam_paper_library_folder_html, fetch_exam_paper_library_html,
    move_exam_paper, rename_exam_paper,
)
from core.apis.exam_security_api import (
    ExamSafePasswordError, is_exam_safe_password_page,
    verify_exam_safe_password,
)
from core.utils.exam_paper_library_parser import (
    parse_exam_paper_library_form_fields, parse_exam_paper_library_html,
)
from ui.dialogs.exam_publish_dialog import ExamPublishDialog
from ui.theme import (
    ThemePalette, apply_theme_stylesheet, bind_theme_tree,
    context_menu_stylesheet, publish_button_stylesheet,
    themed_message_box, themed_text_input,
)


def _build_folder_icon():
    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18"
         viewBox="0 0 24 24">
      <path fill="#D9A441"
            d="M2 5.5A1.5 1.5 0 0 1 3.5 4h6l2 2H20a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z"/>
      <path fill="#F2C45E"
            d="M2.5 9h19l-1.6 8.7a1.6 1.6 0 0 1-1.6 1.3H4.4a1.6 1.6 0 0 1-1.6-1.9z"/>
    </svg>
    """
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(18, 18)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


def _build_move_folder_icon():
    svg = """
    <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"
         viewBox="0 0 24 24">
      <path fill="#59B7F5"
            d="M2 5.5A1.5 1.5 0 0 1 3.5 4h6l2 2H20a2 2 0 0 1 2 2v10a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2z"/>
      <path fill="#86D0FF"
            d="M2.5 9h19l-1.6 8.7a1.6 1.6 0 0 1-1.6 1.3H4.4a1.6 1.6 0 0 1-1.6-1.9z"/>
    </svg>
    """
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(20, 20)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter)
    painter.end()
    return QIcon(pixmap)


def _folder_tree_stylesheet(palette: ThemePalette) -> str:
    return f"""
        QTreeWidget {{
            background-color: {palette.panel_bg};
            color: {palette.text};
            border: 1px solid {palette.border};
            border-radius: 4px;
            outline: none;
        }}
        QTreeWidget::item {{
            padding: 8px 6px;
            border-radius: 3px;
        }}
        QTreeWidget::item:hover {{
            background-color: {palette.hover_bg};
            color: {palette.text};
        }}
        QTreeWidget::item:selected {{
            background-color: {palette.accent};
            color: #ffffff;
        }}
        QTreeWidget::item:selected:hover {{
            background-color: {palette.accent_hover};
            color: #ffffff;
        }}
    """


class ExamPaperFolderChildrenWorker(QThread):
    loaded = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)

    def __init__(
        self, session, course_params, class_id, parent_id, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.parent_id = str(parent_id or "0")

    def run(self):
        try:
            folders = fetch_exam_paper_folders(
                self.session,
                self.course_params,
                self.class_id,
                parent_id=self.parent_id,
            )
        except Exception as exc:
            self.failed.emit(self.parent_id, str(exc))
        else:
            self.loaded.emit(self.parent_id, folders)


class ExamPaperFolderSelectDialog(QDialog):
    def __init__(
        self, folders, session, course_params, class_id, parent=None
    ):
        super().__init__(parent)
        self.setWindowTitle("移动到 (选择目标目录)")
        self.resize(640, 480)
        self.setMinimumSize(480, 360)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self._folder_workers = []
        self._items_by_id = {}
        self._loaded_folder_ids = {"0"}
        self._loading_folder_ids = set()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 8)
        self.folder_tree = QTreeWidget(self)
        self.folder_tree.setHeaderHidden(True)
        self.folder_tree.setIndentation(28)
        apply_theme_stylesheet(
            self.folder_tree, _folder_tree_stylesheet
        )
        layout.addWidget(self.folder_tree, 1)

        self.status_label = QLabel("", self)
        self.status_label.hide()
        layout.addWidget(self.status_label)

        footer = QHBoxLayout()
        footer.addStretch(1)

        self.cancel_button = QPushButton("取消", self)
        self.confirm_button = QPushButton("确定", self)
        apply_theme_stylesheet(
            self.cancel_button,
            lambda palette: f"""
                QPushButton {{
                    background-color: transparent;
                    color: {palette.accent};
                    border: 1px solid {palette.accent};
                    border-radius: 18px;
                    min-width: 90px;
                    padding: 8px 16px;
                }}
                QPushButton:hover {{
                    background-color: {palette.hover_bg};
                }}
            """,
        )
        apply_theme_stylesheet(
            self.confirm_button,
            lambda palette: f"""
                QPushButton {{
                    background-color: {palette.accent};
                    color: #ffffff;
                    border: 1px solid {palette.accent};
                    border-radius: 18px;
                    min-width: 90px;
                    padding: 8px 16px;
                }}
                QPushButton:hover {{
                    background-color: {palette.accent_hover};
                }}
                QPushButton:disabled {{
                    background-color: {palette.disabled_bg};
                    color: {palette.disabled_text};
                    border-color: {palette.border};
                }}
            """,
        )
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.confirm_button)
        layout.addLayout(footer)

        self.cancel_button.clicked.connect(self.reject)
        self.confirm_button.clicked.connect(self.accept)
        self.folder_tree.currentItemChanged.connect(
            self._on_current_item_changed
        )
        self.folder_tree.itemExpanded.connect(self._on_item_expanded)

        root_item = QTreeWidgetItem(self.folder_tree, ["根目录"])
        root_item.setData(0, Qt.ItemDataRole.UserRole, "0")
        root_item.setData(0, Qt.ItemDataRole.UserRole + 1, True)
        root_item.setIcon(0, _build_move_folder_icon())
        root_item.setExpanded(True)
        self._items_by_id["0"] = root_item
        self._add_folder_items(root_item, folders)
        self.folder_tree.setCurrentItem(root_item)
        self.confirm_button.setEnabled(True)
        bind_theme_tree(self)

    def _add_folder_items(self, parent_item, folders):
        for folder in folders:
            folder_id = str(folder["id"])
            item = QTreeWidgetItem(parent_item, [folder["name"]])
            item.setData(0, Qt.ItemDataRole.UserRole, folder_id)
            item.setData(
                0, Qt.ItemDataRole.UserRole + 1, bool(folder["children"])
            )
            item.setIcon(0, _build_move_folder_icon())
            self._items_by_id[folder_id] = item
            if folder["children"]:
                QTreeWidgetItem(item, [""])

    def _on_current_item_changed(self, current, _previous):
        self.confirm_button.setEnabled(current is not None)

    def selected_folder_id(self):
        item = self.folder_tree.currentItem()
        return str(item.data(0, Qt.ItemDataRole.UserRole) or "0")

    def _on_item_expanded(self, item):
        parent_id = str(item.data(0, Qt.ItemDataRole.UserRole) or "0")
        if (
            parent_id in self._loaded_folder_ids
            or parent_id in self._loading_folder_ids
            or not item.data(0, Qt.ItemDataRole.UserRole + 1)
        ):
            return

        while item.childCount():
            item.removeChild(item.child(0))
        QTreeWidgetItem(item, ["正在加载..."])
        self._loading_folder_ids.add(parent_id)
        self._update_controls()
        worker = ExamPaperFolderChildrenWorker(
            self.session,
            self.course_params,
            self.class_id,
            parent_id,
            self,
        )
        self._folder_workers.append(worker)
        worker.loaded.connect(self._on_folder_children_loaded)
        worker.failed.connect(self._on_folder_children_failed)
        worker.finished.connect(self._on_folder_worker_finished)
        worker.start()

    def _on_folder_children_loaded(self, parent_id, folders):
        item = self._items_by_id.get(parent_id)
        if item is None:
            return
        while item.childCount():
            item.removeChild(item.child(0))
        self._loading_folder_ids.discard(parent_id)
        self._loaded_folder_ids.add(parent_id)
        item.setData(0, Qt.ItemDataRole.UserRole + 1, bool(folders))
        self._add_folder_items(item, folders)
        self.status_label.hide()
        self._update_controls()

    def _on_folder_children_failed(self, parent_id, message):
        item = self._items_by_id.get(parent_id)
        if item is not None:
            while item.childCount():
                item.removeChild(item.child(0))
            QTreeWidgetItem(item, ["加载失败，请重新展开重试"])
            item.setExpanded(False)
        self._loading_folder_ids.discard(parent_id)
        self.status_label.setText(f"获取子文件夹失败: {message}")
        self.status_label.show()
        self._update_controls()

    def _on_folder_worker_finished(self):
        worker = self.sender()
        if worker in self._folder_workers:
            self._folder_workers.remove(worker)
            worker.deleteLater()

    def _update_controls(self):
        enabled = not self._loading_folder_ids
        self.confirm_button.setEnabled(
            enabled and self.folder_tree.currentItem() is not None
        )
        self.cancel_button.setEnabled(enabled)

    def reject(self):
        if self._loading_folder_ids:
            return
        super().reject()

    def closeEvent(self, event):
        if self._loading_folder_ids:
            event.ignore()
            return
        super().closeEvent(event)


class RandomPaperBadgeDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        random_info = str(index.data(Qt.ItemDataRole.UserRole + 3) or "")
        if not random_info:
            super().paint(painter, option, index)
            return

        painter.save()
        painter.setFont(option.font)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            background = option.palette.color(QPalette.ColorRole.Highlight)
            text_color = option.palette.color(
                QPalette.ColorRole.HighlightedText
            )
        else:
            base_role = (
                QPalette.ColorRole.AlternateBase
                if index.row() % 2
                else QPalette.ColorRole.Base
            )
            background = option.palette.color(base_role)
            text_color = option.palette.color(QPalette.ColorRole.Text)
        painter.fillRect(option.rect, background)

        padding = 8
        badge_gap = 8
        badge_height = 26
        font_metrics = painter.fontMetrics()
        badge_width = font_metrics.horizontalAdvance(random_info) + 18

        text_left = option.rect.left() + padding
        icon = index.data(Qt.ItemDataRole.DecorationRole)
        if icon and not icon.isNull():
            icon_size = 18
            icon_rect = QRect(
                text_left,
                option.rect.top() + (option.rect.height() - icon_size) // 2,
                icon_size,
                icon_size,
            )
            icon.paint(painter, icon_rect)
            text_left += icon_size + 6

        title = str(
            index.data(Qt.ItemDataRole.UserRole + 2)
            or index.data(Qt.ItemDataRole.DisplayRole)
            or ""
        )
        available_title_width = max(
            0,
            option.rect.right() - padding - text_left - badge_gap - badge_width,
        )
        elided_title = font_metrics.elidedText(
            title,
            Qt.TextElideMode.ElideRight,
            available_title_width,
        )
        title_width = font_metrics.horizontalAdvance(elided_title)
        text_rect = QRect(
            text_left,
            option.rect.top(),
            title_width,
            option.rect.height(),
        )
        badge_rect = QRect(
            text_left + title_width + badge_gap,
            option.rect.top() + (option.rect.height() - badge_height) // 2,
            badge_width,
            badge_height,
        )
        painter.setPen(text_color)
        painter.drawText(
            text_rect,
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            elided_title,
        )

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#5B9DF0"))
        painter.drawRoundedRect(badge_rect, 7, 7)
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(
            badge_rect,
            Qt.AlignmentFlag.AlignCenter,
            random_info,
        )
        painter.restore()


def _extract_progress_counts(progress_node):
    labels = ("待批", "已交", "未交")
    counts = {label: "—" for label in labels}
    if not progress_node:
        return counts

    spans = progress_node.find_all("span", recursive=False)
    for index, span in enumerate(spans[:len(labels)]):
        text = span.get_text(" ", strip=True)
        match = re.search(r"\d+", text)
        count = match.group(0) if match else "0"
        label = next((candidate for candidate in labels if candidate in text), None)
        if label is None:
            label = labels[index]
        counts[label] = count
    return counts


def _query_value(url, keys):
    query = parse_qs(urlsplit(str(url or "")).query, keep_blank_values=True)
    for key in keys:
        values = query.get(key) or []
        if values and str(values[0]).strip():
            return str(values[0]).strip()
    return ""


class ExamListLoadWorker(QThread):
    loaded = pyqtSignal(int, object)
    failed = pyqtSignal(int, str)
    password_required = pyqtSignal(int, str, object)
    password_rejected = pyqtSignal(int, str, object, str)

    URL = "https://mooc2-gray.chaoxing.com/mooc2-ans/exam/test"

    def __init__(
        self, session, course_params, class_id, request_id,
        parent=None, safe_password="",
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id)
        self.request_id = request_id
        self.safe_password = str(safe_password or "")

    def _fetch_exam_page(self, query, form_data, referer):
        return self.session.post(
            self.URL,
            params=query,
            data=form_data,
            headers={
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,"
                    "image/avif,image/webp,image/apng,*/*;q=0.8"
                ),
                "Accept-Language": "zh-CN,zh;q=0.9,en-US;q=0.8,en;q=0.7",
                "Cache-Control": "no-cache",
                "Content-Type": "application/x-www-form-urlencoded",
                "Origin": "https://mooc2-gray.chaoxing.com",
                "Pragma": "no-cache",
                "Referer": referer,
                "User-Agent": (
                    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/154.0.0.0 Safari/537.36"
                ),
            },
            timeout=20,
        )

    def run(self):
        try:
            course_id = str(
                self.course_params.get("courseid")
                or self.course_params.get("courseId")
                or ""
            )
            cpi = str(self.course_params.get("cpi") or "")
            if not course_id or not cpi or not self.class_id:
                raise RuntimeError("课程、班级或考试页面参数缺失")

            query = {
                "courseid": course_id,
                "ut": str(self.course_params.get("ut") or ""),
                "cpi": cpi,
            }
            form_data = {
                "courseid": course_id,
                "cpi": cpi,
                "ut": str(self.course_params.get("ut") or ""),
                "status": "-1",
                "recyle": "0",
                "clazzid": self.class_id,
                "sw": "",
                "size": "12",
                "pageNum": "1",
                "topicid": "0",
                "perspectiveType": "0",
            }
            referer = f"{self.URL}?{urlencode(query)}"
            response = self._fetch_exam_page(query, form_data, referer)
            response.raise_for_status()
            response_url = str(getattr(response, "url", "") or "").lower()
            if "passport2.chaoxing.com" in response_url:
                raise RuntimeError("登录状态已失效，请重新登录")

            if is_exam_safe_password_page(response.text):
                if not self.safe_password:
                    self.password_required.emit(
                        self.request_id,
                        self.class_id,
                        self.course_params,
                    )
                    return

                redirect_url = verify_exam_safe_password(
                    self.session,
                    course_id,
                    cpi,
                    self.safe_password,
                    referer=str(getattr(response, "url", "") or referer),
                )
                self.safe_password = ""
                if redirect_url:
                    response = self.session.get(
                        redirect_url,
                        headers={"Referer": referer},
                        timeout=20,
                    )
                else:
                    response = self._fetch_exam_page(
                        query, form_data, referer
                    )
                response.raise_for_status()
                response_url = str(
                    getattr(response, "url", "") or ""
                ).lower()
                if "passport2.chaoxing.com" in response_url:
                    raise RuntimeError("登录状态已失效，请重新登录")
                if is_exam_safe_password_page(response.text):
                    raise RuntimeError("安全口令验证后仍需要验证，请检查口令或权限")

            page_url = str(getattr(response, "url", "") or "")
            page_course_id = (
                _query_value(page_url, ("courseid", "courseId")) or course_id
            )
            page_class_id = (
                _query_value(page_url, ("clazzid", "clazzId", "classId"))
                or self.class_id
            )
            page_cpi = _query_value(page_url, ("cpi",)) or cpi
            soup = BeautifulSoup(response.text or "", "lxml")
            exams = []
            for item in soup.select("div.taskList ul > li[data]"):
                title_node = item.select_one(".list_li_tit")
                class_node = item.select_one(".list_class")
                time_node = item.select_one("p.list_li_time span")
                progress_node = item.select_one(".piyuePcon")
                marking_node = item.select_one("a.piyueBtn[href]")
                title = title_node.get_text(" ", strip=True) if title_node else ""
                task_id = str(item.get("data") or "").strip()
                if not task_id and not title:
                    continue
                exams.append({
                    "id": task_id,
                    "title": title or "未命名考试",
                    "course_id": page_course_id,
                    "class_id": page_class_id,
                    "cpi": page_cpi,
                    "class_name": (
                        str(class_node.get("title") or "").strip()
                        or class_node.get_text(" ", strip=True)
                        if class_node else ""
                    ),
                    "exam_time": (
                        time_node.get_text(" ", strip=True) if time_node else ""
                    ),
                    "progress_counts": _extract_progress_counts(progress_node),
                    "marking_url": (
                        urljoin(page_url or self.URL, marking_node.get("href", ""))
                        if marking_node else ""
                    ),
                })

            self.loaded.emit(self.request_id, exams)
        except ExamSafePasswordError as exc:
            self.password_rejected.emit(
                self.request_id,
                self.class_id,
                self.course_params,
                str(exc),
            )
        except Exception as exc:
            self.failed.emit(self.request_id, str(exc))
        finally:
            self.safe_password = ""


class ExamPaperLibraryLoadWorker(QThread):
    loaded = pyqtSignal(int, object)
    failed = pyqtSignal(int, str)

    def __init__(
        self, session, course_params, class_id, folder_id, form_fields,
        folder_path, request_id, parent=None,
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.folder_id = str(folder_id or "")
        self.form_fields = dict(form_fields or {})
        self.folder_path = list(folder_path or [])
        self.request_id = request_id

    def run(self):
        try:
            if self.folder_id:
                html = fetch_exam_paper_library_folder_html(
                    self.session,
                    self.course_params,
                    self.class_id,
                    self.folder_id,
                    self.form_fields,
                )
            else:
                html = fetch_exam_paper_library_html(
                    self.session, self.course_params
                )
            page = {
                "items": parse_exam_paper_library_html(html),
                "form_fields": parse_exam_paper_library_form_fields(html),
                "folder_path": self.folder_path,
                "course_id": str(
                    self.course_params.get("courseid")
                    or self.course_params.get("courseId")
                    or ""
                ),
                "class_id": self.class_id,
            }
            self.loaded.emit(self.request_id, page)
        except Exception as exc:
            self.failed.emit(self.request_id, str(exc))


class ExamPaperRenameWorker(QThread):
    completed = pyqtSignal(str, str, object)
    failed = pyqtSignal(str, str, str)

    def __init__(
        self, session, course_params, class_id, paper_id, title, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.paper_id = str(paper_id or "")
        self.title = str(title or "")

    def run(self):
        try:
            result = rename_exam_paper(
                self.session,
                self.course_params,
                self.class_id,
                self.paper_id,
                self.title,
            )
        except Exception as exc:
            self.failed.emit(self.paper_id, self.title, str(exc))
        else:
            self.completed.emit(self.paper_id, self.title, result)


class ExamPaperCopyWorker(QThread):
    completed = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)

    def __init__(
        self, session, course_params, class_id, folder_id, paper_id, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.folder_id = str(folder_id or "0")
        self.paper_id = str(paper_id or "")

    def run(self):
        try:
            result = copy_exam_paper(
                self.session,
                self.course_params,
                self.class_id,
                self.folder_id,
                self.paper_id,
            )
        except Exception as exc:
            self.failed.emit(self.paper_id, str(exc))
        else:
            self.completed.emit(self.paper_id, result)


class ExamPaperDeleteWorker(QThread):
    completed = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)

    def __init__(
        self, session, course_params, class_id, paper_id, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.paper_id = str(paper_id or "")

    def run(self):
        try:
            result = delete_exam_paper(
                self.session,
                self.course_params,
                self.class_id,
                self.paper_id,
            )
        except Exception as exc:
            self.failed.emit(self.paper_id, str(exc))
        else:
            self.completed.emit(self.paper_id, result)


class ExamPaperFolderListWorker(QThread):
    loaded = pyqtSignal(str, str, object)
    failed = pyqtSignal(str, str, str)

    def __init__(
        self, session, course_params, class_id, paper_id, title, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.paper_id = str(paper_id or "")
        self.title = str(title or "")

    def run(self):
        try:
            folders = fetch_exam_paper_folders(
                self.session,
                self.course_params,
                self.class_id,
                parent_id=0,
            )
        except Exception as exc:
            self.failed.emit(self.paper_id, self.title, str(exc))
        else:
            self.loaded.emit(self.paper_id, self.title, folders)


class ExamPaperMoveWorker(QThread):
    completed = pyqtSignal(str, object)
    failed = pyqtSignal(str, str)

    def __init__(
        self, session, course_params, class_id, folder_id, paper_id, parent=None
    ):
        super().__init__(parent)
        self.session = session
        self.course_params = dict(course_params or {})
        self.class_id = str(class_id or "")
        self.folder_id = str(folder_id or "0")
        self.paper_id = str(paper_id or "")

    def run(self):
        try:
            result = move_exam_paper(
                self.session,
                self.course_params,
                self.class_id,
                self.folder_id,
                self.paper_id,
            )
        except Exception as exc:
            self.failed.emit(self.paper_id, str(exc))
        else:
            self.completed.emit(self.paper_id, result)


class ExamView(QWidget):
    review_requested = pyqtSignal(object)

    def __init__(
        self, crawler, get_class_id_callback, get_class_name_callback, parent=None
    ):
        super().__init__(parent)
        self.crawler = crawler
        self.get_class_id_callback = get_class_id_callback
        self.get_class_name_callback = get_class_name_callback
        self._exam_request_id = 0
        self._exam_workers = []
        self._library_request_id = 0
        self._library_workers = []
        self._library_form_fields = {}
        self._library_folder_path = []
        self._library_loaded = False
        self._library_course_id = ""
        self._library_class_id = ""
        self._rename_pending = False
        self._copy_pending = False
        self._delete_pending = False
        self._move_pending = False
        self._pending_move_context = None
        self._marking_buttons = {}
        self._folder_icon = _build_folder_icon()
        self._setup_ui()

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        self.tabs = QTabWidget()
        paper_page = QWidget()
        paper_layout = QVBoxLayout(paper_page)
        paper_layout.setContentsMargins(0, 0, 0, 0)
        paper_layout.setSpacing(12)

        self.status_label = QLabel("选择班级后进入考试以查看考试信息")
        self.status_label.setObjectName("exam_status")
        paper_layout.addWidget(self.status_label)

        self.exam_table = QTableWidget(0, 7)
        self.exam_table.setHorizontalHeaderLabels(
            ["考试名称", "班级", "考试时间", "待批", "已交", "未交", "操作"]
        )
        self.exam_table.verticalHeader().setVisible(False)
        self.exam_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.exam_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.exam_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.exam_table.setWordWrap(True)
        self.exam_table.setAlternatingRowColors(True)
        self.exam_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.exam_table.viewport().installEventFilter(self)
        header = self.exam_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self._resize_exam_columns()
        paper_layout.addWidget(self.exam_table, 1)
        self.tabs.addTab(paper_page, "试卷")

        self.library_page = QWidget()
        library_layout = QVBoxLayout(self.library_page)
        library_navigation_layout = QHBoxLayout()
        self.library_back_button = QPushButton("返回上一级")
        self.library_back_button.setEnabled(False)
        self.library_back_button.clicked.connect(self._go_to_parent_folder)
        library_navigation_layout.addWidget(self.library_back_button)
        self.library_breadcrumb_label = QLabel("全部试卷")
        library_navigation_layout.addWidget(self.library_breadcrumb_label, 1)
        library_layout.addLayout(library_navigation_layout)

        self.library_status_label = QLabel("切换到试卷库后加载")
        self.library_status_label.setObjectName("exam_library_status")
        library_layout.addWidget(self.library_status_label)

        self.library_table = QTableWidget(0, 7)
        self.library_table.setHorizontalHeaderLabels(
            ["试卷名称", "题量", "总分", "难度", "创建者", "发放次数", "操作"]
        )
        self.library_table.verticalHeader().setVisible(False)
        self.library_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers
        )
        self.library_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows
        )
        self.library_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )
        self.library_table.setWordWrap(True)
        self.library_table.setAlternatingRowColors(True)
        self.library_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        library_header = self.library_table.horizontalHeader()
        library_header.setStretchLastSection(False)
        library_header.setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch
        )
        library_column_widths = {
            1: 76,
            2: 86,
            3: 72,
            4: 118,
            5: 100,
            6: 96,
        }
        for column, width in library_column_widths.items():
            library_header.setSectionResizeMode(
                column, QHeaderView.ResizeMode.Fixed
            )
            library_header.resizeSection(column, width)
        self.library_table.setItemDelegateForColumn(
            0, RandomPaperBadgeDelegate(self.library_table)
        )
        self.library_table.cellDoubleClicked.connect(
            self._activate_library_cell
        )
        self.library_table.installEventFilter(self)
        self.library_table.setContextMenuPolicy(
            Qt.ContextMenuPolicy.CustomContextMenu
        )
        self.library_table.customContextMenuRequested.connect(
            self._show_library_context_menu
        )
        library_layout.addWidget(self.library_table, 1)
        self.tabs.addTab(self.library_page, "试卷库")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs, 1)

        apply_theme_stylesheet(self, lambda palette: f"""
            QWidget {{
                background-color: {palette.panel_bg};
                color: {palette.text};
            }}
            QTabWidget::pane {{
                border: 1px solid {palette.border};
                background-color: {palette.panel_bg};
            }}
            QTabBar::tab {{
                background-color: {palette.panel_alt_bg};
                color: {palette.text_muted};
                border: 1px solid {palette.border};
                padding: 7px 16px;
                margin-right: 2px;
            }}
            QTabBar::tab:selected {{
                background-color: {palette.panel_bg};
                color: {palette.accent};
                border-bottom-color: {palette.panel_bg};
            }}
            QTabBar::tab:hover:!selected {{
                color: {palette.text};
            }}
            QTableWidget {{
                background-color: {palette.panel_bg};
                color: {palette.text};
                border: 1px solid {palette.border};
                gridline-color: {palette.border};
                selection-background-color: {palette.accent};
                selection-color: #ffffff;
            }}
            QTableWidget::item {{
                padding: 6px;
            }}
            QTableWidget::item:alternate {{
                background-color: {palette.panel_alt_bg};
            }}
            QTableWidget::item:selected,
            QTableWidget::item:alternate:selected {{
                background-color: {palette.accent};
                color: #ffffff;
            }}
            QPushButton {{
                background-color: {palette.accent};
                color: #ffffff;
                border: none;
                border-radius: 4px;
                padding: 5px 12px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {palette.accent_hover};
            }}
            QPushButton:pressed {{
                background-color: {palette.accent_focus};
            }}
            QPushButton:disabled {{
                background-color: {palette.disabled_bg};
                color: {palette.disabled_text};
                border: 1px solid {palette.border};
            }}
            QHeaderView::section {{
                background-color: {palette.panel_alt_bg};
                color: {palette.text};
                border: none;
                border-bottom: 1px solid {palette.border};
                padding: 7px;
            }}
            QLabel#exam_status {{
                color: {palette.text_muted};
            }}
            QLabel#exam_library_status {{
                color: {palette.text_muted};
            }}
        """)
        bind_theme_tree(self)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._resize_exam_columns)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(0, self._resize_exam_columns)

    def eventFilter(self, watched, event):
        if (
            hasattr(self, "library_table")
            and watched is self.library_table
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
        ):
            self._activate_library_cell(
                self.library_table.currentRow(),
                self.library_table.currentColumn(),
            )
            return True
        if (
            hasattr(self, "exam_table")
            and watched is self.exam_table.viewport()
            and event.type() == QEvent.Type.Resize
        ):
            QTimer.singleShot(0, self._resize_exam_columns)
        return super().eventFilter(watched, event)

    def _resize_exam_columns(self):
        if not hasattr(self, "exam_table"):
            return

        available_width = self.exam_table.viewport().width()
        if available_width <= 0:
            available_width = self.exam_table.width()

        min_widths = (240, 150, 170, 76, 76, 76, 90)
        if available_width < sum(min_widths):
            widths = min_widths
        else:
            action_width = 90
            extra_width = available_width - sum(min_widths)
            title_width = 240 + min(int(extra_width * 0.35), 180)
            count_width = 76 + min(int(extra_width * 0.10), 34)
            metadata_extra = extra_width - (title_width - 240) - 3 * (count_width - 76)
            class_extra = int(metadata_extra * 0.45)
            class_width = 150 + class_extra
            time_width = 170 + metadata_extra - class_extra
            widths = (
                title_width,
                class_width,
                time_width,
                count_width,
                count_width,
                count_width,
                action_width,
            )

        for column, width in enumerate(widths):
            self.exam_table.setColumnWidth(column, width)

    def on_show(self):
        if self.tabs.currentWidget() is self.library_page:
            self._load_exam_paper_library()
            return

        self._exam_request_id += 1
        request_id = self._exam_request_id
        class_id = str(self.get_class_id_callback() or "").strip()
        if not class_id:
            self._marking_buttons = {}
            self.exam_table.setRowCount(0)
            self.status_label.setText("请先在顶部选择班级")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        if not (course_params.get("courseid") or course_params.get("courseId")):
            self.status_label.setText("请先选择课程")
            return

        self._load_exam_list(class_id, course_params, request_id)

    def on_course_changed(self):
        self._exam_request_id += 1
        self._library_request_id += 1
        self._marking_buttons = {}
        self.exam_table.setRowCount(0)
        self.status_label.setText("选择班级后进入考试以查看考试信息")
        self.status_label.show()

        self._library_loaded = False
        self._library_course_id = ""
        self._library_class_id = ""
        self._library_folder_path = []
        self._library_form_fields = {}
        self.library_table.setRowCount(0)
        self.library_status_label.setText("切换到试卷库后加载")
        self.library_status_label.show()
        self._refresh_library_breadcrumb()

    def _on_tab_changed(self, index):
        if self.tabs.widget(index) is self.library_page:
            self._load_exam_paper_library()
        else:
            self.on_show()

    def _load_exam_paper_library(self):
        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        course_id = str(
            course_params.get("courseid")
            or course_params.get("courseId")
            or ""
        ).strip()
        class_id = str(self.get_class_id_callback() or "").strip()
        if not course_id:
            self._library_request_id += 1
            self._library_loaded = False
            self._library_folder_path = []
            self._library_form_fields = {}
            self.library_table.setRowCount(0)
            self.library_status_label.show()
            self.library_status_label.setText("请先选择课程")
            self._refresh_library_breadcrumb()
            return

        if (
            self._library_loaded
            and course_id == self._library_course_id
            and class_id == self._library_class_id
        ):
            return

        self._library_folder_path = []
        self._library_form_fields = {}
        self._start_exam_paper_library_load(
            course_params,
            class_id=class_id,
        )

    def _start_exam_paper_library_load(
        self, course_params, class_id, folder_id="", folder_path=None
    ):
        self._library_request_id += 1
        request_id = self._library_request_id
        self.library_table.setRowCount(0)
        self.library_status_label.show()
        if folder_id and folder_path:
            self.library_status_label.setText(
                f"正在加载文件夹“{folder_path[-1][1]}”..."
            )
        else:
            self.library_status_label.setText("正在加载试卷库...")

        worker = ExamPaperLibraryLoadWorker(
            self.crawler.session,
            course_params,
            class_id,
            folder_id,
            self._library_form_fields,
            folder_path,
            request_id,
            self,
        )
        self._library_workers.append(worker)
        worker.loaded.connect(self._on_exam_paper_library_loaded)
        worker.failed.connect(self._on_exam_paper_library_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_library_loaded(self, request_id, items):
        if request_id != self._library_request_id:
            return

        page = items
        library_items = page["items"]
        self._library_form_fields = (
            page["form_fields"] or self._library_form_fields
        )
        self._library_folder_path = page["folder_path"]
        self._library_course_id = page["course_id"]
        self._library_class_id = page["class_id"]
        self._library_loaded = True
        self._refresh_library_breadcrumb()

        self.library_table.setRowCount(len(library_items))
        for row, item in enumerate(library_items):
            values = (
                item.title,
                item.question_count,
                item.total_score,
                item.difficulty,
                item.creator,
                item.publish_count,
            )
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                tooltip = (
                    f"{value}  {item.random_info}"
                    if column == 0 and item.random_info
                    else value
                )
                cell.setToolTip(tooltip)
                cell.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter
                    | (
                        Qt.AlignmentFlag.AlignLeft
                        if column == 0
                        else Qt.AlignmentFlag.AlignCenter
                    )
                )
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item.paper_id)
                    cell.setData(Qt.ItemDataRole.UserRole + 1, item.is_folder)
                    cell.setData(Qt.ItemDataRole.UserRole + 2, item.title)
                    cell.setData(Qt.ItemDataRole.UserRole + 3, item.random_info)
                    if item.is_folder:
                        cell.setIcon(self._folder_icon)
                self.library_table.setItem(row, column, cell)
            if item.is_folder:
                self.library_table.setItem(
                    row, 6, QTableWidgetItem("---")
                )
            else:
                publish_button = QPushButton("发布")
                publish_button.setCursor(Qt.CursorShape.PointingHandCursor)
                publish_button.setToolTip("设置考试发布选项")
                apply_theme_stylesheet(
                    publish_button, publish_button_stylesheet
                )
                publish_button.clicked.connect(
                    lambda _checked=False, paper_id=item.paper_id,
                    title=item.title, score=item.total_score:
                    self._open_exam_publish_dialog(paper_id, title, score)
                )
                action_widget = QWidget(self.library_table)
                action_layout = QHBoxLayout(action_widget)
                action_layout.setContentsMargins(6, 2, 6, 2)
                action_layout.setSpacing(0)
                action_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
                action_layout.addWidget(publish_button)
                self.library_table.setCellWidget(row, 6, action_widget)
        self.library_table.resizeRowsToContents()
        for row in range(len(library_items)):
            self.library_table.setRowHeight(
                row, max(self.library_table.rowHeight(row), 40)
            )

        if library_items:
            self.library_status_label.hide()
        else:
            empty_text = (
                "该文件夹暂无试卷"
                if self._library_folder_path
                else "试卷库暂无试卷"
            )
            self.library_status_label.setText(empty_text)
            self.library_status_label.show()

    def _open_exam_publish_dialog(self, paper_id, title, full_score):
        session = getattr(self.crawler, "session", None)
        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = dict(
            getattr(session_manager, "course_params", {}) or {}
        )
        class_id = str(
            self._library_class_id
            or self.get_class_id_callback()
            or ""
        ).strip()
        class_name = str(self.get_class_name_callback() or "").strip()
        dialog = ExamPublishDialog(
            title,
            class_name,
            full_score,
            self,
            session=session,
            course_params=course_params,
            class_id=class_id,
            paper_id=paper_id,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.publish_succeeded:
            self._refresh_current_paper_library("考试已发布，正在刷新列表...")

    def _activate_library_item(self, item):
        if item is None:
            return
        title_item = self.library_table.item(item.row(), 0)
        if not title_item or not title_item.data(Qt.ItemDataRole.UserRole + 1):
            return

        folder_id = str(
            title_item.data(Qt.ItemDataRole.UserRole) or ""
        ).strip()
        if not folder_id:
            self.library_status_label.show()
            self.library_status_label.setText("该文件夹缺少有效标识，无法打开")
            return

        class_id = str(self.get_class_id_callback() or "").strip()
        if not class_id:
            self.library_status_label.show()
            self.library_status_label.setText("请先选择班级再打开文件夹")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        course_id = str(
            course_params.get("courseid")
            or course_params.get("courseId")
            or ""
        ).strip()
        if (
            not self._library_loaded
            or course_id != self._library_course_id
            or (
                self._library_folder_path
                and class_id != self._library_class_id
            )
            or not self._library_form_fields
        ):
            self._library_loaded = False
            self._library_folder_path = []
            self._library_form_fields = {}
            self._start_exam_paper_library_load(
                course_params, class_id=class_id
            )
            return

        folder_path = [
            *self._library_folder_path,
            (
                folder_id,
                str(
                    title_item.data(Qt.ItemDataRole.UserRole + 2)
                    or title_item.text()
                ),
            ),
        ]
        self._start_exam_paper_library_load(
            course_params,
            class_id,
            folder_id=folder_id,
            folder_path=folder_path,
        )

    def _activate_library_cell(self, row, column):
        if row < 0:
            return
        item = self.library_table.item(row, column)
        if item is None:
            item = self.library_table.item(row, 0)
        self._activate_library_item(item)

    def _show_library_context_menu(self, position):
        index = self.library_table.indexAt(position)
        if not index.isValid():
            return

        title_item = self.library_table.item(index.row(), 0)
        if (
            not title_item
            or title_item.data(Qt.ItemDataRole.UserRole + 1)
            or not title_item.data(Qt.ItemDataRole.UserRole)
        ):
            return

        self.library_table.selectRow(index.row())
        title = str(
            title_item.data(Qt.ItemDataRole.UserRole + 2)
            or title_item.text()
        )
        paper_id = str(title_item.data(Qt.ItemDataRole.UserRole) or "")
        menu = self._create_library_context_menu(title, paper_id)
        menu.exec(self.library_table.viewport().mapToGlobal(position))

    def _create_library_context_menu(self, title, paper_id=""):
        menu = QMenu(self)
        apply_theme_stylesheet(menu, context_menu_stylesheet())

        action = menu.addAction("✏️ 重命名")
        action.triggered.connect(
            lambda checked=False:
                self._rename_exam_paper(paper_id, title)
        )
        menu.addSeparator()

        for action_name, label in (
            ("移动", "📁 移动到"),
            ("复制", "📋 复制"),
            ("删除", "🗑️ 删除"),
        ):
            action = menu.addAction(label)
            if action_name == "复制":
                action.triggered.connect(
                    lambda checked=False, selected_paper_id=paper_id:
                        self._copy_exam_paper(selected_paper_id)
                )
            elif action_name == "移动":
                action.triggered.connect(
                    lambda checked=False, selected_paper_id=paper_id,
                    paper_title=title:
                        self._move_exam_paper(
                            selected_paper_id, paper_title
                        )
                )
            elif action_name == "删除":
                action.triggered.connect(
                    lambda checked=False, selected_paper_id=paper_id,
                    paper_title=title:
                        self._delete_exam_paper(
                            selected_paper_id, paper_title
                        )
                )
            else:
                action.triggered.connect(
                    lambda checked=False, name=action_name, paper_title=title:
                        self._on_library_context_action(name, paper_title)
                )
        return menu

    def _on_library_context_action(self, action_name, title):
        self.library_status_label.show()
        self.library_status_label.setText(
            f"“{title}”的{action_name}功能暂未接入"
        )

    def _rename_exam_paper(self, paper_id, old_title):
        if (
            self._rename_pending
            or self._copy_pending
            or self._delete_pending
            or self._move_pending
        ):
            self.library_status_label.show()
            self.library_status_label.setText("已有试卷操作正在进行")
            return

        new_title, accepted = themed_text_input(
            self,
            "重命名试卷",
            "请输入新的试卷名称:",
            old_title,
        )
        if not accepted:
            return

        new_title = str(new_title or "").strip()
        if not new_title:
            self.library_status_label.show()
            self.library_status_label.setText("试卷名称不能为空")
            return
        if new_title == old_title:
            self.library_status_label.show()
            self.library_status_label.setText("试卷名称未改变")
            return
        if not paper_id:
            self.library_status_label.show()
            self.library_status_label.setText("缺少试卷 ID，无法重命名")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        session = getattr(self.crawler, "session", None)
        if session is None or not self._library_class_id:
            self.library_status_label.show()
            self.library_status_label.setText("无法获取登录状态或班级信息")
            return

        self._rename_pending = True
        self.library_status_label.show()
        self.library_status_label.setText(f"正在重命名试卷“{old_title}”...")
        worker = ExamPaperRenameWorker(
            session,
            course_params,
            self._library_class_id,
            paper_id,
            new_title,
            self,
        )
        self._library_workers.append(worker)
        worker.completed.connect(self._on_exam_paper_rename_completed)
        worker.failed.connect(self._on_exam_paper_rename_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_rename_completed(self, _paper_id, new_title, result):
        self._rename_pending = False
        if not result.get("status"):
            message = result.get("msg") or "未知错误"
            self.library_status_label.show()
            self.library_status_label.setText(
                f"试卷重命名失败: {message}"
            )
            return

        self._refresh_current_paper_library(
            f"试卷已重命名为“{new_title}”，正在刷新列表..."
        )

    def _on_exam_paper_rename_failed(self, _paper_id, _new_title, message):
        self._rename_pending = False
        self.library_status_label.show()
        self.library_status_label.setText(f"试卷重命名失败: {message}")

    def _copy_exam_paper(self, paper_id):
        if (
            self._rename_pending
            or self._copy_pending
            or self._delete_pending
            or self._move_pending
        ):
            self.library_status_label.show()
            self.library_status_label.setText("已有试卷操作正在进行")
            return
        if not paper_id:
            self.library_status_label.show()
            self.library_status_label.setText("缺少试卷 ID，无法复制")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        session = getattr(self.crawler, "session", None)
        if session is None or not self._library_class_id:
            self.library_status_label.show()
            self.library_status_label.setText("无法获取登录状态或班级信息")
            return

        folder_id = (
            self._library_folder_path[-1][0]
            if self._library_folder_path else "0"
        )
        self._copy_pending = True
        self.library_status_label.show()
        self.library_status_label.setText("正在复制试卷...")
        worker = ExamPaperCopyWorker(
            session,
            course_params,
            self._library_class_id,
            folder_id,
            paper_id,
            self,
        )
        self._library_workers.append(worker)
        worker.completed.connect(self._on_exam_paper_copy_completed)
        worker.failed.connect(self._on_exam_paper_copy_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_copy_completed(self, _paper_id, result):
        self._copy_pending = False
        if not result.get("status"):
            message = result.get("msg") or "未知错误"
            self.library_status_label.show()
            self.library_status_label.setText(f"试卷复制失败: {message}")
            return

        message = result.get("msg") or "试卷复制成功"
        self._refresh_current_paper_library(f"{message}，正在刷新列表...")

    def _on_exam_paper_copy_failed(self, _paper_id, message):
        self._copy_pending = False
        self.library_status_label.show()
        self.library_status_label.setText(f"试卷复制失败: {message}")

    def _move_exam_paper(self, paper_id, title):
        if (
            self._rename_pending
            or self._copy_pending
            or self._delete_pending
            or self._move_pending
        ):
            self.library_status_label.show()
            self.library_status_label.setText("已有试卷操作正在进行")
            return
        if not paper_id:
            self.library_status_label.show()
            self.library_status_label.setText("缺少试卷 ID，无法移动")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = dict(
            getattr(session_manager, "course_params", {}) or {}
        )
        session = getattr(self.crawler, "session", None)
        if session is None or not self._library_class_id:
            self.library_status_label.show()
            self.library_status_label.setText("无法获取登录状态或班级信息")
            return

        self._move_pending = True
        self._pending_move_context = (
            session,
            course_params,
            self._library_class_id,
            paper_id,
            title,
        )
        self.library_status_label.show()
        self.library_status_label.setText(
            f"正在加载试卷“{title}”的目标文件夹..."
        )
        worker = ExamPaperFolderListWorker(
            session,
            course_params,
            self._library_class_id,
            paper_id,
            title,
            self,
        )
        self._library_workers.append(worker)
        worker.loaded.connect(self._on_exam_paper_folders_loaded)
        worker.failed.connect(self._on_exam_paper_folders_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_folders_loaded(self, paper_id, title, folders):
        if not self._move_pending or self._pending_move_context is None:
            return

        session, course_params, class_id, paper_id, title = (
            self._pending_move_context
        )
        dialog = ExamPaperFolderSelectDialog(
            folders, session, course_params, class_id, self
        )
        result = dialog.exec()
        if result != QDialog.DialogCode.Accepted:
            dialog.deleteLater()
            self._move_pending = False
            self._pending_move_context = None
            self.library_status_label.show()
            self.library_status_label.setText("已取消移动")
            return

        folder_id = dialog.selected_folder_id()
        dialog.deleteLater()
        self.library_status_label.show()
        self.library_status_label.setText(
            f"正在移动试卷“{title}”..."
        )
        worker = ExamPaperMoveWorker(
            session,
            course_params,
            class_id,
            folder_id,
            paper_id,
            self,
        )
        self._library_workers.append(worker)
        worker.completed.connect(self._on_exam_paper_move_completed)
        worker.failed.connect(self._on_exam_paper_move_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_folders_failed(self, _paper_id, _title, message):
        self._move_pending = False
        self._pending_move_context = None
        self.library_status_label.show()
        self.library_status_label.setText(
            f"获取目标文件夹失败: {message}"
        )

    def _on_exam_paper_move_completed(self, _paper_id, result):
        self._move_pending = False
        self._pending_move_context = None
        if not result.get("status"):
            message = result.get("msg") or "未知错误"
            self.library_status_label.show()
            self.library_status_label.setText(f"试卷移动失败: {message}")
            return

        message = result.get("msg") or "移动成功"
        self._refresh_current_paper_library(
            f"{message}，正在刷新列表..."
        )

    def _on_exam_paper_move_failed(self, _paper_id, message):
        self._move_pending = False
        self._pending_move_context = None
        self.library_status_label.show()
        self.library_status_label.setText(f"试卷移动失败: {message}")

    def _delete_exam_paper(self, paper_id, title):
        if (
            self._rename_pending
            or self._copy_pending
            or self._delete_pending
            or self._move_pending
        ):
            self.library_status_label.show()
            self.library_status_label.setText("已有试卷操作正在进行")
            return

        reply = themed_message_box(
            self,
            "确认删除",
            f"确定删除试卷“{title}”吗？此操作可能无法撤销。",
            QMessageBox.Icon.Warning,
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if not paper_id:
            self.library_status_label.show()
            self.library_status_label.setText("缺少试卷 ID，无法删除")
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        session = getattr(self.crawler, "session", None)
        if session is None or not self._library_class_id:
            self.library_status_label.show()
            self.library_status_label.setText("无法获取登录状态或班级信息")
            return

        self._delete_pending = True
        self.library_status_label.show()
        self.library_status_label.setText(f"正在删除试卷“{title}”...")
        worker = ExamPaperDeleteWorker(
            session,
            course_params,
            self._library_class_id,
            paper_id,
            self,
        )
        self._library_workers.append(worker)
        worker.completed.connect(self._on_exam_paper_delete_completed)
        worker.failed.connect(self._on_exam_paper_delete_failed)
        worker.finished.connect(self._on_exam_paper_library_worker_finished)
        worker.start()

    def _on_exam_paper_delete_completed(self, _paper_id, result):
        self._delete_pending = False
        if not result.get("status"):
            message = result.get("msg") or "未知错误"
            self.library_status_label.show()
            self.library_status_label.setText(f"试卷删除失败: {message}")
            return

        message = result.get("msg") or "删除成功"
        self._refresh_current_paper_library(
            f"{message}，正在刷新列表..."
        )

    def _on_exam_paper_delete_failed(self, _paper_id, message):
        self._delete_pending = False
        self.library_status_label.show()
        self.library_status_label.setText(f"试卷删除失败: {message}")

    def _refresh_current_paper_library(self, status_message):
        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        course_id = str(
            course_params.get("courseid")
            or course_params.get("courseId")
            or ""
        ).strip()
        class_id = str(self.get_class_id_callback() or "").strip()
        if (
            course_id != self._library_course_id
            or class_id != self._library_class_id
        ):
            self._library_folder_path = []
            self._library_form_fields = {}
            folder_path = []
        else:
            folder_path = list(self._library_folder_path)

        folder_id = folder_path[-1][0] if folder_path else ""
        self._library_loaded = False
        self.library_status_label.show()
        self.library_status_label.setText(status_message)
        self._start_exam_paper_library_load(
            course_params,
            class_id,
            folder_id=folder_id,
            folder_path=folder_path,
        )

    def _go_to_parent_folder(self):
        if not self._library_folder_path:
            return

        session_manager = getattr(self.crawler, "session_manager", None)
        course_params = getattr(session_manager, "course_params", {}) or {}
        course_id = str(
            course_params.get("courseid")
            or course_params.get("courseId")
            or ""
        ).strip()
        class_id = str(self.get_class_id_callback() or "").strip()
        if (
            course_id != self._library_course_id
            or class_id != self._library_class_id
        ):
            self._library_folder_path = []
            self._library_form_fields = {}
            self._library_loaded = False
            self._start_exam_paper_library_load(
                course_params, class_id=class_id
            )
            return

        parent_path = self._library_folder_path[:-1]
        if not parent_path:
            self._library_folder_path = []
            self._library_form_fields = {}
            self._library_loaded = False
            self._start_exam_paper_library_load(
                course_params,
                class_id=str(self.get_class_id_callback() or "").strip(),
            )
            return

        parent_id = parent_path[-1][0]
        self._start_exam_paper_library_load(
            course_params,
            class_id=self._library_class_id,
            folder_id=parent_id,
            folder_path=parent_path,
        )

    def _refresh_library_breadcrumb(self):
        labels = ["全部试卷"]
        labels.extend(name for _folder_id, name in self._library_folder_path)
        self.library_breadcrumb_label.setText(" / ".join(labels))
        self.library_back_button.setEnabled(bool(self._library_folder_path))

    def _on_exam_paper_library_failed(self, request_id, message):
        if request_id != self._library_request_id:
            return
        self._library_loaded = False
        self.library_status_label.show()
        self.library_status_label.setText(f"试卷库加载失败: {message}")

    def _on_exam_paper_library_worker_finished(self):
        worker = self.sender()
        if worker in self._library_workers:
            self._library_workers.remove(worker)
            worker.deleteLater()

    def _load_exam_list(
        self, class_id, course_params, request_id, safe_password=""
    ):
        self._marking_buttons = {}
        self.exam_table.setRowCount(0)
        class_name = str(self.get_class_name_callback() or "").strip()
        loading_text = (
            f"正在加载“{class_name}”的考试列表..."
            if class_name else "正在加载考试列表..."
        )
        self.status_label.show()
        self.status_label.setText(loading_text)

        worker = ExamListLoadWorker(
            self.crawler.session,
            course_params,
            class_id,
            request_id,
            self,
            safe_password=safe_password,
        )
        self._exam_workers.append(worker)
        worker.loaded.connect(self._on_exam_list_loaded)
        worker.failed.connect(self._on_exam_list_failed)
        worker.password_required.connect(self._on_exam_password_required)
        worker.password_rejected.connect(self._on_exam_password_rejected)
        worker.finished.connect(self._on_exam_worker_finished)
        worker.start()

    def _on_exam_password_required(self, request_id, class_id, course_params):
        self._prompt_exam_safe_password(
            request_id, class_id, course_params
        )

    def _on_exam_password_rejected(
        self, request_id, class_id, course_params, message
    ):
        self._prompt_exam_safe_password(
            request_id, class_id, course_params, error_message=message
        )

    def _prompt_exam_safe_password(
        self, request_id, class_id, course_params, error_message=""
    ):
        if request_id != self._exam_request_id:
            return
        label = "该课程设置了安全口令，请输入后继续："
        if error_message:
            label = f"{error_message}\n请重新输入安全口令："
        password, accepted = themed_text_input(
            self,
            "验证考试安全口令",
            label,
            echo_mode=QLineEdit.EchoMode.Password,
        )
        if not accepted:
            self.status_label.setText("已取消安全口令验证")
            return
        if not password:
            self.status_label.setText("安全口令不能为空")
            return
        self._load_exam_list(
            class_id,
            course_params,
            request_id,
            safe_password=password,
        )

    def _on_exam_list_loaded(self, request_id, exams):
        if request_id != self._exam_request_id:
            return
        self.exam_table.setRowCount(len(exams))
        for row, exam in enumerate(exams):
            values = (
                exam["title"],
                exam["class_name"],
                exam["exam_time"],
                exam["progress_counts"]["待批"],
                exam["progress_counts"]["已交"],
                exam["progress_counts"]["未交"],
            )
            for column, value in enumerate(values):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignVCenter
                    | (
                        Qt.AlignmentFlag.AlignLeft
                        if column == 0
                        else Qt.AlignmentFlag.AlignCenter
                    )
                )
                item.setData(Qt.ItemDataRole.UserRole, exam["id"])
                self.exam_table.setItem(row, column, item)
            marking_button = QPushButton("批阅")
            marking_button.setMinimumHeight(36)
            marking_button.setEnabled(bool(exam["marking_url"]))
            if not exam["marking_url"]:
                marking_button.setToolTip("该考试没有可用的批阅入口")
            marking_button.clicked.connect(
                lambda checked=False, entry=exam: self.review_requested.emit(entry)
            )
            self.exam_table.setCellWidget(row, 6, marking_button)
            self._marking_buttons[exam["id"]] = marking_button
        self.exam_table.resizeRowsToContents()
        for row in range(len(exams)):
            self.exam_table.setRowHeight(
                row, max(self.exam_table.rowHeight(row), 44)
            )
        if exams:
            self.status_label.clear()
            self.status_label.hide()
        else:
            self.status_label.setText("该班级暂无考试")
            self.status_label.show()

    def _on_exam_list_failed(self, request_id, message):
        if request_id != self._exam_request_id:
            return
        self.status_label.show()
        self.status_label.setText(f"考试列表加载失败: {message}")

    def _on_exam_worker_finished(self):
        worker = self.sender()
        if worker in self._exam_workers:
            self._exam_workers.remove(worker)
            worker.deleteLater()
