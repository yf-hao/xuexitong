"""
云盘视图
"""
import os

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, 
    QTableWidget, QTableWidgetItem, QHeaderView, 
    QAbstractItemView, QFrame, QMenu, QFileDialog, QMessageBox, QInputDialog
)
from PyQt6.QtCore import Qt, pyqtSignal, QThread, QSettings, QStandardPaths
from PyQt6.QtGui import QColor, QAction
from ui.cloud_drive_upload import FolderUploadThread
from ui.theme import apply_theme_stylesheet, bind_theme_tree, get_theme_palette, theme_manager


class DownloadThread(QThread):
    """下载线程（支持进度反馈）"""

    file_started = pyqtSignal(str, int)       # 文件名, 文件大小
    file_progress = pyqtSignal(int, int)      # 已下载字节, 总字节
    finished_signal = pyqtSignal(dict)        # 下载完成信号
    status_message = pyqtSignal(str)          # 状态栏消息

    def __init__(self, crawler, download_type, **kwargs):
        super().__init__()
        self.crawler = crawler
        self.download_type = download_type  # 'file' or 'folder'
        self.kwargs = kwargs
        self._is_cancelled = False

    def cancel(self):
        """请求取消下载"""
        self._is_cancelled = True

    def run(self):
        """执行下载"""
        try:
            if self.download_type == 'file':
                # 文件下载：添加进度回调
                def on_progress(downloaded, total):
                    if self._is_cancelled:
                        return
                    self.file_progress.emit(downloaded, total)

                def should_cancel():
                    return self._is_cancelled

                # 将进度回调注入 kwargs，移除非 API 参数
                file_kwargs = self.kwargs.copy()
                file_kwargs['progress_callback'] = on_progress
                file_kwargs['cancel_callback'] = should_cancel
                file_kwargs.pop('file_data', None)  # 移除 UI 层参数

                # 尝试获取文件名用于显示
                file_data = self.kwargs.get('file_data')
                if file_data:
                    self.file_started.emit(
                        file_data.get('name', '未知文件'),
                        file_data.get('filesize', 0)
                    )

                result = self.crawler.download_file(**file_kwargs)
            else:
                result = self.crawler.download_folder(**self.kwargs)

            self.finished_signal.emit(result)
        except Exception as e:
            self.finished_signal.emit({
                "success": False,
                "error": str(e)
            })


class BatchDownloadThread(QThread):
    """批量下载线程"""

    finished_signal = pyqtSignal(dict)

    def __init__(self, crawler, items, cloud_info, current_folder_id, save_path):
        super().__init__()
        self.crawler = crawler
        self.items = items
        self.cloud_info = cloud_info
        self.current_folder_id = current_folder_id
        self.save_path = save_path

    def run(self):
        summary = {
            "success": True,
            "save_path": self.save_path,
            "total_items": len(self.items),
            "completed_items": 0,
            "downloaded_files": 0,
            "failed_items": [],
        }

        try:
            for item in self.items:
                item_name = item.get("name", "未知")
                if item.get("isfile"):
                    local_name = (
                        item_name[:-len("__temp__.ts")]
                        if item_name.endswith("__temp__.ts") else item_name
                    )
                    result = self.crawler.download_file(
                        file_id=item.get("id"),
                        encrypted_id=item.get("encryptedId"),
                        puid=self.cloud_info.get("currentPuid"),
                        current_folder_id=self.current_folder_id,
                        token=self.cloud_info.get("token"),
                        save_path=os.path.join(self.save_path, local_name),
                    )
                    if result.get("success"):
                        summary["completed_items"] += 1
                        summary["downloaded_files"] += 1
                    else:
                        summary["failed_items"].append({
                            "name": item_name,
                            "error": result.get("error", "未知错误"),
                        })
                else:
                    result = self.crawler.download_folder(
                        folder_id=item.get("id"),
                        folder_name=item_name,
                        puid=self.cloud_info.get("currentPuid"),
                        enc=self.cloud_info.get("encstr"),
                        token=self.cloud_info.get("token"),
                        save_path=self.save_path,
                    )
                    if result.get("success"):
                        summary["completed_items"] += 1
                        summary["downloaded_files"] += result.get("downloaded_files", 0)
                        failed_files = result.get("failed_files", [])
                        if failed_files:
                            summary["failed_items"].append({
                                "name": item_name,
                                "error": result.get("message", "部分文件下载失败"),
                            })
                    else:
                        summary["failed_items"].append({
                            "name": item_name,
                            "error": result.get("error", "未知错误"),
                        })

            self.finished_signal.emit(summary)
        except Exception as e:
            self.finished_signal.emit({
                "success": False,
                "save_path": self.save_path,
                "total_items": len(self.items),
                "completed_items": summary["completed_items"],
                "downloaded_files": summary["downloaded_files"],
                "failed_items": summary["failed_items"],
                "error": str(e),
            })


class UploadThread(QThread):
    """上传线程（支持进度反馈）"""

    # 信号定义
    file_started = pyqtSignal(str, int)       # 文件名, 文件大小(字节)
    file_progress = pyqtSignal(int, int)      # 已上传字节, 总字节
    file_finished = pyqtSignal(dict)          # 单个文件完成结果
    all_finished = pyqtSignal(dict)           # 全部完成汇总
    status_message = pyqtSignal(str)          # 状态栏消息

    def __init__(self, crawler, file_paths, cloud_info, current_folder_id):
        super().__init__()
        self.crawler = crawler
        self.file_paths = file_paths
        self.cloud_info = cloud_info
        self.current_folder_id = current_folder_id
        self._is_cancelled = False

    def cancel(self):
        """请求取消上传（当前文件完成后停止）"""
        self._is_cancelled = True

    def run(self):
        total_count = len(self.file_paths)
        success_files = []
        failed_files = []

        for index, file_path in enumerate(self.file_paths, start=1):
            if self._is_cancelled:
                break

            import os
            filename = os.path.basename(file_path)
            file_size = os.path.getsize(file_path)

            self.status_message.emit(f"正在上传 ({index}/{total_count}) {filename}...")
            self.file_started.emit(filename, file_size)

            try:
                # 第一步：生成上传URL
                url_result = self.crawler.generate_upload_url(
                    puid=self.cloud_info.get("currentPuid"),
                    folder_id=self.current_folder_id,
                    _token=self.cloud_info.get("_token"),
                    p_auth_token=self.cloud_info.get("token")
                )

                if not url_result.get("success"):
                    failed_files.append((filename, url_result.get("error", "生成上传URL失败")))
                    self.file_finished.emit({
                        "success": False,
                        "filename": filename,
                        "error": url_result.get("error", "生成上传URL失败")
                    })
                    continue

                # 第二步：上传文件（带进度回调和取消）
                def on_progress(uploaded, total):
                    if self._is_cancelled:
                        return
                    self.file_progress.emit(uploaded, total)

                def should_cancel():
                    return self._is_cancelled

                upload_result = self.crawler.upload_file_to_cloud(
                    upload_url=url_result.get("upload_url"),
                    file_path=file_path,
                    token=self.cloud_info.get("token"),
                    progress_callback=on_progress,
                    cancel_callback=should_cancel
                )

                error_text = str(upload_result.get("error", ""))
                unsupported_markers = ("不能识别的文件类型", "不支持的文件类型", "文件类型不支持")
                if (not upload_result.get("success") and not upload_result.get("cancelled")
                        and (str(upload_result.get("code")) == "-6"
                             or any(marker in error_text for marker in unsupported_markers))):
                    retry_url = self.crawler.generate_upload_url(
                        puid=self.cloud_info.get("currentPuid"),
                        folder_id=self.current_folder_id,
                        _token=self.cloud_info.get("_token"),
                        p_auth_token=self.cloud_info.get("token"),
                    )
                    if retry_url.get("success"):
                        upload_result = self.crawler.upload_file_to_cloud(
                            upload_url=retry_url.get("upload_url"),
                            file_path=file_path,
                            token=self.cloud_info.get("token"),
                            progress_callback=on_progress,
                            cancel_callback=should_cancel,
                            upload_filename=filename + "__temp__.ts",
                        )

                if upload_result.get("success"):
                    success_files.append(filename)
                    self.file_finished.emit({
                        "success": True,
                        "filename": filename,
                        "message": upload_result.get("message", "上传成功")
                    })
                else:
                    failed_files.append((filename, upload_result.get("error", "上传失败")))
                    self.file_finished.emit({
                        "success": False,
                        "filename": filename,
                        "error": upload_result.get("error", "上传失败")
                    })

            except Exception as e:
                error_msg = str(e)
                failed_files.append((filename, error_msg))
                self.file_finished.emit({
                    "success": False,
                    "filename": filename,
                    "error": error_msg
                })

        self.all_finished.emit({
            "success": len(success_files) > 0,
            "total_count": total_count,
            "success_files": success_files,
            "failed_files": failed_files,
            "cancelled": self._is_cancelled
        })


class CloudDriveView(QWidget):
    """云盘视图"""

    CHECKBOX_COLUMN = 0
    NAME_COLUMN = 1
    TYPE_COLUMN = 2
    SIZE_COLUMN = 3
    MODIFY_TIME_COLUMN = 4
    DOWNLOAD_DIR_SETTING_KEY = "cloud_drive/download_dir"

    status_update = pyqtSignal(str)
    
    def __init__(self, crawler, parent=None):
        super().__init__(parent)
        self.crawler = crawler
        self.settings = QSettings("HaoSoft", "XuexitongManager")
        self.cloud_info = None
        self.current_folder_id = None  # 当前文件夹ID
        self.path_stack = []  # 路径栈：[(folder_id, folder_name), ...]
        self.download_thread = None
        self.upload_thread = None
        self.folder_upload_thread = None
        self.folder_upload_progress_dialog = None
        self.folder_upload_total_count = 0
        self.folder_upload_completed_count = 0
        self.setup_ui()

    def _primary_button_style(self, palette):
        return f"""
            QPushButton {{
                background-color: {palette.accent};
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 13px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {palette.accent_hover};
            }}
            QPushButton:pressed {{
                background-color: {palette.accent_focus};
            }}
        """

    def _secondary_button_style(self, palette):
        return f"""
            QPushButton {{
                background-color: {palette.panel_alt_bg};
                color: {palette.text_secondary};
                border: 1px solid {palette.border};
                border-radius: 6px;
                padding: 8px 16px;
                font-size: 13px;
            }}
            QPushButton:hover {{
                background-color: {palette.hover_bg};
                border: 1px solid {palette.accent};
            }}
            QPushButton:pressed {{
                background-color: {palette.panel_bg};
            }}
        """

    def _file_container_style(self, palette):
        return f"""
            QFrame {{
                background-color: {palette.card_bg};
                border: 1px solid {palette.border};
                border-radius: 12px;
            }}
        """

    def _file_table_style(self, palette):
        return f"""
            QTableWidget {{
                background-color: transparent;
                border: none;
                border-radius: 12px;
                gridline-color: transparent;
                color: {palette.text_secondary};
                font-size: 14px;
            }}
            QTableWidget::item {{
                padding: 15px 10px;
                border-bottom: 1px solid {palette.border};
            }}
            QTableWidget::item:selected {{
                background-color: {palette.accent};
                color: #ffffff;
            }}
            QTableWidget::item:selected:!active {{
                background-color: {palette.accent};
                color: #ffffff;
            }}
            QTableWidget::item:hover:!selected {{
                background-color: {palette.hover_bg};
            }}
            QTableWidget::indicator {{
                width: 16px;
                height: 16px;
                border-radius: 4px;
                border: 1px solid {palette.border};
                background-color: {palette.panel_bg};
            }}
            QTableWidget::indicator:hover {{
                border: 1px solid {palette.accent};
                background-color: {palette.hover_bg};
            }}
            QTableWidget::indicator:checked {{
                border: 1px solid {palette.accent};
                background-color: {palette.accent};
            }}
            QTableWidget::indicator:checked:hover {{
                border: 1px solid {palette.accent_hover};
                background-color: {palette.accent_hover};
            }}
            QHeaderView::section {{
                background-color: {palette.panel_alt_bg};
                color: {palette.text_muted};
                padding: 12px 10px;
                border: none;
                border-bottom: 2px solid {palette.border};
                font-weight: bold;
                font-size: 14px;
            }}
            QTableWidget QScrollBar:vertical {{
                background-color: {palette.panel_bg};
                width: 12px;
                border-radius: 6px;
            }}
            QTableWidget QScrollBar::handle:vertical {{
                background-color: {palette.border_strong};
                border-radius: 6px;
                min-height: 20px;
            }}
            QTableWidget QScrollBar::handle:vertical:hover {{
                background-color: {palette.text_muted};
            }}
            QTableWidget QScrollBar::add-line:vertical,
            QTableWidget QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
        """

    def _title_label_style(self, palette):
        return f"font-size: 18px; font-weight: bold; color: {palette.text};"

    def _meta_label_style(self, palette):
        return f"color: {palette.text_muted}; font-size: 14px;"

    def _breadcrumb_style(self, palette, current: bool = False):
        if current:
            return f"""
                QLabel {{
                    color: {palette.text};
                    font-size: 13px;
                    padding: 5px 10px;
                    background-color: {palette.hover_bg};
                    border-radius: 4px;
                }}
            """
        return f"""
            QLabel {{
                color: {palette.accent};
                font-size: 13px;
                padding: 5px 10px;
                background-color: {palette.panel_bg};
                border-radius: 4px;
            }}
            QLabel:hover {{
                background-color: {palette.hover_bg};
                text-decoration: underline;
            }}
        """

    def _menu_style(self, palette):
        return f"""
            QMenu {{
                background-color: {palette.hover_bg};
                color: {palette.text_secondary};
                border: 1px solid {palette.border_strong};
                border-radius: 6px;
                padding: 5px;
            }}
            QMenu::item {{
                padding: 8px 25px;
                border-radius: 4px;
            }}
            QMenu::item:selected {{
                background-color: {palette.accent};
                color: #ffffff;
            }}
            QMenu::separator {{
                height: 1px;
                background-color: {palette.border_strong};
                margin: 5px 10px;
            }}
        """

    def _loading_label_style(self, palette):
        return f"""
            QLabel {{
                color: {palette.accent};
                background-color: {palette.card_bg};
                border: 1px solid {palette.border};
                border-radius: 12px;
                padding: 40px;
                font-size: 16px;
            }}
        """

    def _move_dialog_style(self, palette):
        return f"""
            QDialog {{
                background-color: {palette.panel_bg};
            }}
            QLabel {{
                color: {palette.text_secondary};
            }}
            QTreeWidget {{
                background-color: {palette.panel_alt_bg};
                color: {palette.text_secondary};
                border: 1px solid {palette.border_strong};
                border-radius: 6px;
                padding: 5px;
                font-size: 14px;
            }}
            QTreeWidget::item {{
                padding: 4px 2px;
                border-radius: 4px;
                height: 24px;
            }}
            QTreeWidget::item:selected {{
                background-color: {palette.accent};
                color: #ffffff;
            }}
            QTreeWidget::item:hover:!selected {{
                background-color: {palette.hover_bg};
            }}
        """

    def _dialog_button_box_style(self, palette):
        return f"""
            QPushButton {{
                background-color: {palette.accent};
                color: #ffffff;
                border: none;
                border-radius: 6px;
                padding: 8px 20px;
                font-size: 13px;
                min-width: 80px;
            }}
            QPushButton:hover {{
                background-color: {palette.accent_hover};
            }}
            QPushButton:pressed {{
                background-color: {palette.accent_focus};
            }}
        """
    
    def setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 20, 10, 10)
        layout.setSpacing(10)
        
        # 标题栏
        header_layout = QHBoxLayout()
        
        title = QLabel("云盘")
        apply_theme_stylesheet(title, self._title_label_style)
        header_layout.addWidget(title)
        
        # 用户信息标签
        self.user_info_label = QLabel("")
        apply_theme_stylesheet(self.user_info_label, self._meta_label_style)
        header_layout.addWidget(self.user_info_label)
        
        header_layout.addStretch()
        
        # 文件计数标签
        self.file_count_label = QLabel("共 0 项")
        apply_theme_stylesheet(self.file_count_label, self._meta_label_style)
        header_layout.addWidget(self.file_count_label)
        
        layout.addLayout(header_layout)
        
        # 路径导航栏
        self.path_layout = QHBoxLayout()
        self.path_layout.setSpacing(5)
        
        self.path_home_btn = QLabel("根目录")
        apply_theme_stylesheet(self.path_home_btn, lambda palette: self._breadcrumb_style(palette, current=False))
        self.path_home_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.path_home_btn.mousePressEvent = lambda e: self.navigate_to_root()
        
        self.path_layout.addWidget(self.path_home_btn)
        self.path_layout.addStretch()
        
        # 上传文件按钮
        from PyQt6.QtWidgets import QPushButton
        self.upload_btn = QPushButton("📤 上传文件")
        apply_theme_stylesheet(self.upload_btn, self._primary_button_style)
        self.upload_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upload_btn.clicked.connect(self.upload_file)
        self.path_layout.addWidget(self.upload_btn)

        self.upload_folder_btn = QPushButton("📁 上传文件夹")
        apply_theme_stylesheet(self.upload_folder_btn, self._secondary_button_style)
        self.upload_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.upload_folder_btn.clicked.connect(self.upload_folder)
        self.path_layout.addWidget(self.upload_folder_btn)
        
        # 新建文件夹按钮
        self.new_folder_btn = QPushButton("📁 新建文件夹")
        apply_theme_stylesheet(self.new_folder_btn, self._secondary_button_style)
        self.new_folder_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_folder_btn.clicked.connect(self.create_folder)
        self.path_layout.addWidget(self.new_folder_btn)

        self.download_btn = QPushButton("⬇️ 下载")
        apply_theme_stylesheet(self.download_btn, self._secondary_button_style)
        self.download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.download_btn.clicked.connect(self.download_selected_items)
        self.path_layout.addWidget(self.download_btn)
        
        layout.addLayout(self.path_layout)
        
        # 文件列表容器
        self.file_container = QFrame()
        apply_theme_stylesheet(self.file_container, self._file_container_style)
        container_layout = QVBoxLayout(self.file_container)
        container_layout.setContentsMargins(0, 0, 0, 0)
        
        # 文件列表表格
        self.file_table = QTableWidget()
        self.file_table.setColumnCount(5)
        self.file_table.setHorizontalHeaderLabels(["选择", "名称", "类型", "大小", "修改时间"])
        
        apply_theme_stylesheet(self.file_table, self._file_table_style)
        
        # 设置列宽
        header = self.file_table.horizontalHeader()
        header.setSectionResizeMode(self.CHECKBOX_COLUMN, QHeaderView.ResizeMode.Fixed)
        self.file_table.setColumnWidth(self.CHECKBOX_COLUMN, 56)
        header.setSectionResizeMode(self.NAME_COLUMN, QHeaderView.ResizeMode.Stretch)  # 名称列自动伸展
        header.setSectionResizeMode(self.TYPE_COLUMN, QHeaderView.ResizeMode.ResizeToContents)  # 类型列
        header.setSectionResizeMode(self.SIZE_COLUMN, QHeaderView.ResizeMode.ResizeToContents)  # 大小列
        header.setSectionResizeMode(self.MODIFY_TIME_COLUMN, QHeaderView.ResizeMode.ResizeToContents)  # 时间列
        header.sectionClicked.connect(self.on_header_clicked)  # 表头点击事件
        
        # 排序状态
        self.sort_column = -1  # -1 表示默认排序（按topsort）
        self.sort_order = Qt.SortOrder.DescendingOrder  # 排序顺序
        self.current_file_list = []  # 当前文件列表缓存
        
        # 其他表格设置
        self.file_table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.file_table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.file_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.file_table.setAlternatingRowColors(False)  # 不使用交替行颜色，使用自定义样式
        self.file_table.verticalHeader().setVisible(False)
        self.file_table.setShowGrid(False)
        self.file_table.verticalHeader().setDefaultSectionSize(50)  # 设置行高为50像素
        self.file_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)  # 启用自定义右键菜单
        self.file_table.customContextMenuRequested.connect(self.show_context_menu)  # 连接右键菜单事件
        
        # 双击事件
        self.file_table.cellDoubleClicked.connect(self.on_cell_double_clicked)
        
        container_layout.addWidget(self.file_table)
        layout.addWidget(self.file_container)
        
        # 加载提示标签
        self.loading_label = QLabel("正在加载云盘文件...")
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        apply_theme_stylesheet(self.loading_label, self._loading_label_style)
        layout.addWidget(self.loading_label)
        self.loading_label.hide()
        bind_theme_tree(self)
    
    def refresh_info(self):
        """刷新云盘信息"""
        self.status_update.emit("正在获取云盘信息...")
        self.file_container.hide()
        self.loading_label.show()
        self.loading_label.setText("正在加载云盘文件...")
        
        try:
            # 调用云盘 API
            result = self.crawler.get_cloud_drive_base_info()
            
            if result.get("success"):
                # 保存云盘信息
                self.cloud_info = result.get("cloud_info", {})
                # 添加token信息到cloud_info
                if "token" in result:
                    self.cloud_info["token"] = result["token"]
                
                # 保存根目录ID
                if "rootdir" in self.cloud_info:
                    self.current_folder_id = self.cloud_info["rootdir"]
                
                # 更新用户信息标签
                if "realname" in self.cloud_info:
                    self.user_info_label.setText(f"用户: {self.cloud_info['realname']}")
                
                # 显示文件列表
                if "file_list" in result:
                    self.display_file_list(result["file_list"])
                    self.file_count_label.setText(f"共 {result.get('file_count', len(result['file_list']))} 项")
                else:
                    self.file_count_label.setText("共 0 项")
                    self.file_table.setRowCount(0)
                
                # 重置路径导航
                self.reset_path_navigation()
                
                self.loading_label.hide()
                self.file_container.show()
                self.status_update.emit("云盘信息获取成功")
            else:
                self.loading_label.setText(f"加载失败: {result.get('error', '未知错误')}")
                self.status_update.emit("云盘信息获取失败")
                
        except Exception as e:
            self.loading_label.setText(f"加载出错: {str(e)}")
            self.status_update.emit(f"获取云盘信息出错: {str(e)}")
    
    def reset_path_navigation(self):
        """重置路径导航栏"""
        # 清空路径栈
        self.path_stack = []
        
        # 找到 stretch 的位置
        stretch_index = -1
        for i in range(self.path_layout.count()):
            item = self.path_layout.itemAt(i)
            if item and item.spacerItem():
                stretch_index = i
                break
        
        # 如果找到 stretch，删除根目录按钮和 stretch 之间的所有元素
        if stretch_index > 1:
            for i in range(stretch_index - 1, 0, -1):
                item = self.path_layout.takeAt(i)
                if item.widget():
                    item.widget().deleteLater()
    
    def get_file_icon(self, item):
        """根据文件类型获取图标"""
        if not item.get("isfile"):
            return "📁"
        
        suffix = item.get("suffix", "").lower()
        
        # 压缩文件
        if suffix in ["zip", "rar", "7z", "tar", "gz", "bz2"]:
            return "📦"
        
        # 文档文件
        if suffix in ["doc", "docx", "pdf", "txt", "md"]:
            return "📝"
        
        # 表格文件
        if suffix in ["xls", "xlsx", "csv"]:
            return "📊"
        
        # 演示文件
        if suffix in ["ppt", "pptx"]:
            return "📽️"
        
        # 图片文件
        if suffix in ["jpg", "jpeg", "png", "gif", "bmp", "svg", "webp"]:
            return "🖼️"
        
        # 视频文件
        if suffix in ["mp4", "avi", "mkv", "mov", "wmv", "flv"]:
            return "🎬"
        
        # 音频文件
        if suffix in ["mp3", "wav", "flac", "aac", "ogg"]:
            return "🎵"
        
        # 代码文件
        if suffix in ["py", "js", "java", "cpp", "c", "h", "html", "css", "json", "xml"]:
            return "💻"
        
        # 默认文件图标
        return "📄"
    
    def display_file_list(self, file_list):
        """显示文件列表"""
        palette = get_theme_palette(theme_manager().mode)
        primary_text = QColor(palette.text)
        secondary_text = QColor(palette.text_muted)

        # 缓存文件列表
        self.current_file_list = file_list
        
        # 根据排序状态排序
        if self.sort_column == -1:
            # 默认排序：按 topsort 降序
            sorted_list = sorted(file_list, key=lambda x: x.get("topsort", 0), reverse=True)
        elif self.sort_column == self.MODIFY_TIME_COLUMN:
            # 按修改时间排序
            sorted_list = sorted(file_list, key=lambda x: x.get("modifyDate", 0), 
                               reverse=(self.sort_order == Qt.SortOrder.DescendingOrder))
        else:
            sorted_list = file_list
        
        self.file_table.setRowCount(len(sorted_list))
        
        for row, item in enumerate(sorted_list):
            checkbox_item = QTableWidgetItem()
            checkbox_item.setFlags(
                Qt.ItemFlag.ItemIsEnabled
                | Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsSelectable
            )
            checkbox_item.setCheckState(Qt.CheckState.Unchecked)
            checkbox_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self.file_table.setItem(row, self.CHECKBOX_COLUMN, checkbox_item)

            # 名称列
            name = item.get("name", "未知")
            icon = self.get_file_icon(item)
            # 如果置顶，添加标记
            topsort = item.get("topsort", 0)
            if topsort > 0:
                display_name = f"{icon} {name} 🏷️"
            else:
                display_name = f"{icon} {name}"
            name_item = QTableWidgetItem(display_name)
            name_item.setData(Qt.ItemDataRole.UserRole, item)  # 存储原始数据
            name_item.setForeground(primary_text)
            self.file_table.setItem(row, self.NAME_COLUMN, name_item)
            
            # 类型列
            if item.get("isfile"):
                file_type = item.get("suffix", "文件").upper()
                type_text = f"{file_type} 文件"
            else:
                type_text = "文件夹"
            type_item = QTableWidgetItem(type_text)
            type_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            type_item.setForeground(secondary_text)
            self.file_table.setItem(row, self.TYPE_COLUMN, type_item)
            
            # 大小列
            if item.get("isfile") and item.get("filesize", 0) > 0:
                size_text = self.format_file_size(item["filesize"])
            else:
                size_text = "-"
            size_item = QTableWidgetItem(size_text)
            size_item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            size_item.setForeground(secondary_text)
            self.file_table.setItem(row, self.SIZE_COLUMN, size_item)
            
            # 修改时间列
            modify_date = item.get("modifyDate", 0)
            if modify_date:
                from datetime import datetime
                try:
                    dt = datetime.fromtimestamp(modify_date / 1000)
                    time_text = dt.strftime("%Y-%m-%d %H:%M")
                except:
                    time_text = "-"
            else:
                time_text = "-"
            time_item = QTableWidgetItem(time_text)
            time_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            time_item.setForeground(secondary_text)
            self.file_table.setItem(row, self.MODIFY_TIME_COLUMN, time_item)
    
    def format_file_size(self, size):
        """格式化文件大小"""
        if size < 1024:
            return f"{size} B"
        elif size < 1024 * 1024:
            return f"{size/1024:.1f} KB"
        elif size < 1024 * 1024 * 1024:
            return f"{size/1024/1024:.1f} MB"
        else:
            return f"{size/1024/1024/1024:.1f} GB"
    
    def on_header_clicked(self, column):
        """表头点击事件"""
        # 只处理修改时间列
        if column == self.MODIFY_TIME_COLUMN:
            if self.sort_column == column:
                # 切换排序顺序
                self.sort_order = Qt.SortOrder.AscendingOrder if self.sort_order == Qt.SortOrder.DescendingOrder else Qt.SortOrder.DescendingOrder
            else:
                # 切换到修改时间列，默认降序
                self.sort_column = column
                self.sort_order = Qt.SortOrder.DescendingOrder
        else:
            # 点击其他列，恢复默认排序
            self.sort_column = -1
        
        # 重新显示列表
        if self.current_file_list:
            self.display_file_list(self.current_file_list)
    
    def on_cell_double_clicked(self, row, column):
        """双击单元格事件"""
        if column == self.CHECKBOX_COLUMN:
            return

        item = self.file_table.item(row, self.NAME_COLUMN)
        if not item:
            return
        
        file_data = item.data(Qt.ItemDataRole.UserRole)
        if not file_data:
            return
        
        # 如果是文件夹，进入该文件夹
        if not file_data.get("isfile"):
            folder_id = file_data.get("id")
            folder_name = file_data.get("name", "未知文件夹")
            self.navigate_to_folder(folder_id, folder_name)
    
    def show_context_menu(self, position):
        """显示右键菜单"""
        clicked_item = self.file_table.itemAt(position)
        if clicked_item is not None:
            current_row = clicked_item.row()
            self.file_table.selectRow(current_row)
        else:
            current_row = self.file_table.currentRow()
            if current_row < 0:
                return
        
        # 获取当前项的数据
        item = self.file_table.item(current_row, self.NAME_COLUMN)
        if not item:
            return
        
        file_data = item.data(Qt.ItemDataRole.UserRole)
        if not file_data:
            return
        
        # 创建右键菜单
        menu = QMenu(self)
        apply_theme_stylesheet(menu, self._menu_style)
        
        # 添加菜单项
        download_action = QAction("⬇️ 下载", self)
        rename_action = QAction("✏️ 重命名", self)
        move_action = QAction("📁 移动到", self)
        delete_action = QAction("🗑️ 删除", self)
        
        # 根据置顶状态添加相应菜单项
        topsort = file_data.get("topsort", 0)
        if topsort == 0:
            pin_action = QAction("📌 置顶", self)
        else:
            pin_action = QAction("📌 取消置顶", self)
        
        # 设置菜单项样式
        for action in [download_action, rename_action, move_action, delete_action, pin_action]:
            action.setFont(self.font())
        
        # 连接下载动作
        download_action.triggered.connect(lambda: self.download_file(file_data))
        
        # 连接重命名动作
        rename_action.triggered.connect(lambda: self.rename_item(file_data))
        
        # 连接移动动作
        move_action.triggered.connect(lambda: self.move_item(file_data))
        
        # 连接删除动作
        delete_action.triggered.connect(lambda: self.delete_item(file_data))
        
        # 连接置顶/取消置顶动作
        pin_action.triggered.connect(lambda: self.toggle_pin(file_data))
        
        menu.addAction(pin_action)
        menu.addSeparator()
        menu.addAction(download_action)
        menu.addSeparator()
        menu.addAction(rename_action)
        menu.addAction(move_action)
        menu.addSeparator()
        menu.addAction(delete_action)
        
        # 在鼠标位置显示菜单
        menu.exec(self.file_table.viewport().mapToGlobal(position))

    def _get_row_file_data(self, row):
        item = self.file_table.item(row, self.NAME_COLUMN)
        if not item:
            return None
        return item.data(Qt.ItemDataRole.UserRole)

    def _get_default_download_dir(self):
        saved_dir = str(self.settings.value(self.DOWNLOAD_DIR_SETTING_KEY, "") or "").strip()
        if saved_dir and os.path.isdir(saved_dir):
            return saved_dir

        default_dir = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        if default_dir:
            return default_dir
        return os.path.join(os.path.expanduser("~"), "Downloads")

    def _remember_download_dir(self, path):
        if path:
            self.settings.setValue(self.DOWNLOAD_DIR_SETTING_KEY, path)

    def get_checked_items(self):
        checked_items = []
        for row in range(self.file_table.rowCount()):
            checkbox_item = self.file_table.item(row, self.CHECKBOX_COLUMN)
            if checkbox_item and checkbox_item.checkState() == Qt.CheckState.Checked:
                file_data = self._get_row_file_data(row)
                if file_data:
                    checked_items.append(file_data)
        return checked_items

    def clear_checked_items(self):
        """清除当前列表中的勾选状态。"""
        for row in range(self.file_table.rowCount()):
            checkbox_item = self.file_table.item(row, self.CHECKBOX_COLUMN)
            if checkbox_item:
                checkbox_item.setCheckState(Qt.CheckState.Unchecked)

    def download_selected_items(self):
        """批量下载勾选的文件和文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return

        selected_items = self.get_checked_items()
        if not selected_items:
            QMessageBox.information(self, "提示", "请先勾选要下载的文件或文件夹")
            return

        save_path = QFileDialog.getExistingDirectory(
            self,
            "选择下载目录",
            self._get_default_download_dir(),
            QFileDialog.Option.ShowDirsOnly,
        )
        if not save_path:
            return

        self._remember_download_dir(save_path)
        self.status_update.emit(f"正在批量下载 {len(selected_items)} 个项目...")

        self.download_thread = BatchDownloadThread(
            self.crawler,
            selected_items,
            self.cloud_info,
            self.current_folder_id,
            save_path,
        )

        def on_batch_download_finished(result):
            self.clear_checked_items()

            if not result.get("success"):
                self.status_update.emit(f"下载失败: {result.get('error')}")
                QMessageBox.critical(self, "批量下载失败", f"错误: {result.get('error')}")
                return

            total_items = result.get("total_items", 0)
            completed_items = result.get("completed_items", 0)
            downloaded_files = result.get("downloaded_files", 0)
            failed_items = result.get("failed_items", [])

            if failed_items:
                failed_names = [f"{item['name']}: {item['error']}" for item in failed_items[:5]]
                message = (
                    f"批量下载完成：成功 {completed_items}/{total_items} 个项目\n"
                    f"共下载 {downloaded_files} 个文件\n\n"
                    f"保存到:\n{result.get('save_path')}\n\n"
                    f"失败项目：\n" + "\n".join(failed_names)
                )
                if len(failed_items) > 5:
                    message += f"\n... 等 {len(failed_items)} 个项目"
                QMessageBox.warning(self, "批量下载完成（部分失败）", message)
            else:
                self.status_update.emit(f"批量下载成功: {downloaded_files} 个文件")
                QMessageBox.information(
                    self,
                    "批量下载成功",
                    f"已保存到:\n{result.get('save_path')}\n\n共下载 {downloaded_files} 个文件",
                )

        self.download_thread.finished_signal.connect(on_batch_download_finished)
        self.download_thread.start()
    
    def download_file(self, file_data):
        """下载文件或文件夹（带进度显示）"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return

        is_file = file_data.get("isfile", False)
        item_name = file_data.get("name", "未知")

        if is_file:
            suggested_name = (
                item_name[:-len("__temp__.ts")]
                if item_name.endswith("__temp__.ts") else item_name
            )
            # 下载文件：选择保存位置
            save_path, _ = QFileDialog.getSaveFileName(
                self,
                "保存文件",
                os.path.join(self._get_default_download_dir(), suggested_name),
                "所有文件 (*.*)",
            )

            if not save_path:
                return

            self._remember_download_dir(os.path.dirname(save_path) or self._get_default_download_dir())

            # 创建进度对话框
            from PyQt6.QtWidgets import QProgressDialog

            self.progress_dialog = QProgressDialog(self)
            self.progress_dialog.setWindowTitle("下载文件")
            self.progress_dialog.setLabelText(f"准备下载: {item_name}")
            self.progress_dialog.setCancelButtonText("取消")
            self.progress_dialog.setMinimumDuration(0)
            self.progress_dialog.setMinimum(0)
            self.progress_dialog.setMaximum(100)
            self.progress_dialog.setValue(0)
            self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
            self.progress_dialog.setAutoReset(False)
            self.progress_dialog.setAutoClose(False)

            # 创建下载线程
            self.download_thread = DownloadThread(
                self.crawler,
                'file',
                file_id=file_data.get("id"),
                encrypted_id=file_data.get("encryptedId"),
                puid=self.cloud_info.get("currentPuid"),
                current_folder_id=self.current_folder_id,
                token=self.cloud_info.get("token"),
                save_path=save_path,
                file_data=file_data  # 传递 file_data 用于显示文件名和大小
            )

            # 连接进度信号
            self.download_thread.file_started.connect(
                lambda name, size: self.progress_dialog.setLabelText(
                    f"正在下载: {name}\n大小: {self.format_file_size(size)}"
                )
            )

            self.download_thread.file_progress.connect(
                lambda downloaded, total: self.progress_dialog.setValue(
                    int(downloaded / total * 100) if total > 0 else 0
                )
            )

            self.download_thread.status_message.connect(self.status_update.emit)

            # 取消按钮：先断开进度信号（防止已排队的信号重新弹出对话框），再请求线程取消
            def on_cancel():
                try:
                    self.download_thread.file_progress.disconnect()
                except Exception:
                    pass
                self.download_thread.cancel()

            self.progress_dialog.canceled.connect(on_cancel)

            def on_download_finished(result):
                self.progress_dialog.close()
                if result.get("cancelled"):
                    self.status_update.emit("下载已取消")
                elif result.get("success"):
                    self.status_update.emit(f"下载成功: {result.get('filename')}")
                else:
                    self.status_update.emit(f"下载失败: {result.get('error')}")
                    QMessageBox.critical(
                        self,
                        "下载失败",
                        f"错误: {result.get('error')}"
                    )

            self.download_thread.finished_signal.connect(on_download_finished)
            self.download_thread.start()

        else:
            # 下载文件夹：选择目录（文件夹下载暂不支持单文件进度）
            save_path = QFileDialog.getExistingDirectory(
                self,
                "选择保存位置",
                self._get_default_download_dir(),
                QFileDialog.Option.ShowDirsOnly,
            )

            if not save_path:
                return

            self._remember_download_dir(save_path)

            self.status_update.emit(f"正在打包下载 {item_name}...")

            # 创建下载线程
            self.download_thread = DownloadThread(
                self.crawler,
                'folder',
                folder_id=file_data.get("id"),
                folder_name=item_name,
                puid=self.cloud_info.get("currentPuid"),
                enc=self.cloud_info.get("encstr"),
                token=self.cloud_info.get("token"),
                save_path=save_path
            )

            def on_download_finished(result):
                if result.get("success"):
                    total = result.get("total_files", 0)
                    downloaded = result.get("downloaded_files", 0)
                    failed = result.get("failed_files", [])

                    if failed:
                        failed_names = [f["name"] for f in failed[:5]]
                        msg = f"下载完成：成功 {downloaded}/{total} 个文件\n\n失败的文件：\n" + "\n".join(failed_names)
                        if len(failed) > 5:
                            msg += f"\n... 等 {len(failed)} 个文件"
                        QMessageBox.warning(
                            self,
                            "下载完成（部分失败）",
                            msg
                        )
                    else:
                        self.status_update.emit(f"下载成功: {downloaded} 个文件")
                        QMessageBox.information(
                            self,
                            "下载成功",
                            f"已保存到:\n{result.get('file_path')}\n\n共 {downloaded} 个文件"
                        )
                else:
                    self.status_update.emit(f"下载失败: {result.get('error')}")
                    QMessageBox.critical(
                        self,
                        "下载失败",
                        f"错误: {result.get('error')}"
                    )

            self.download_thread.finished_signal.connect(on_download_finished)
            self.download_thread.start()
    
    def rename_item(self, file_data):
        """重命名文件或文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        
        current_name = file_data.get("name", "")
        
        # 弹出输入对话框
        new_name, ok = QInputDialog.getText(
            self,
            "重命名",
            "请输入新名称:",
            text=current_name
        )
        
        if not ok or not new_name or new_name == current_name:
            return
        
        self.status_update.emit(f"正在重命名...")
        
        try:
            # 调用重命名API
            result = self.crawler.rename_cloud_drive_item(
                item_id=file_data.get("id"),
                parent_id=self.current_folder_id,
                new_name=new_name,
                token=self.cloud_info.get("token")
            )
            
            if result.get("success"):
                self.status_update.emit(f"重命名成功")
                QMessageBox.information(
                    self,
                    "重命名成功",
                    f"已重命名为: {new_name}"
                )
                # 刷新当前文件夹列表
                if self.current_folder_id == self.cloud_info.get("rootdir"):
                    # 在根目录，刷新整个页面
                    self.refresh_info()
                else:
                    # 在子文件夹中，重新加载当前文件夹
                    self.navigate_to_folder(self.current_folder_id, "当前文件夹")
            else:
                self.status_update.emit(f"重命名失败: {result.get('error')}")
                QMessageBox.critical(
                    self,
                    "重命名失败",
                    f"错误: {result.get('error')}"
                )
                
        except Exception as e:
            self.status_update.emit(f"重命名出错: {str(e)}")
            QMessageBox.critical(
                self,
                "重命名出错",
                f"错误: {str(e)}"
            )
    
    def delete_item(self, file_data):
        """删除文件或文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        
        item_name = file_data.get("name", "未知")
        is_file = file_data.get("isfile", False)
        
        # 确认对话框
        msg_type = "文件" if is_file else "文件夹"
        reply = QMessageBox.question(
            self,
            "确认删除",
            f"确定要删除{msg_type} '{item_name}' 吗？\n\n删除后可在回收站中恢复。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No
        )
        
        if reply != QMessageBox.StandardButton.Yes:
            return
        
        self.status_update.emit(f"正在删除 {item_name}...")
        
        try:
            # 调用删除API
            result = self.crawler.delete_cloud_drive_item(
                item_id=file_data.get("id"),
                encrypted_id=file_data.get("encryptedId"),
                puid=self.cloud_info.get("currentPuid"),
                token=self.cloud_info.get("token")
            )
            
            if result.get("success"):
                self.status_update.emit(f"删除成功")
                QMessageBox.information(
                    self,
                    "删除成功",
                    f"已删除: {item_name}"
                )
                # 刷新当前文件夹列表
                if self.current_folder_id == self.cloud_info.get("rootdir"):
                    self.refresh_info()
                else:
                    self.navigate_to_folder(self.current_folder_id, "当前文件夹")
            else:
                self.status_update.emit(f"删除失败: {result.get('error')}")
                QMessageBox.critical(
                    self,
                    "删除失败",
                    f"错误: {result.get('error')}"
                )
                
        except Exception as e:
            self.status_update.emit(f"删除出错: {str(e)}")
            QMessageBox.critical(
                self,
                "删除出错",
                f"错误: {str(e)}"
            )
    
    def toggle_pin(self, file_data):
        """置顶或取消置顶文件/文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        
        topsort = file_data.get("topsort", 0)
        item_name = file_data.get("name", "未知")
        item_id = file_data.get("id")
        
        if topsort == 0:
            # 置顶操作
            self.status_update.emit(f"正在置顶: {item_name}...")
            
            try:
                result = self.crawler.set_top(
                    item_id=item_id,
                    parent_id=self.current_folder_id,
                    token=self.cloud_info.get("token")
                )
                
                if result.get("success"):
                    self.status_update.emit(f"置顶成功")
                    # 刷新当前文件夹列表
                    if self.current_folder_id == self.cloud_info.get("rootdir"):
                        self.refresh_info()
                    else:
                        self.navigate_to_folder(self.current_folder_id, "当前文件夹")
                else:
                    self.status_update.emit(f"置顶失败: {result.get('error')}")
                    QMessageBox.critical(self, "置顶失败", f"错误: {result.get('error')}")
                    
            except Exception as e:
                self.status_update.emit(f"置顶出错: {str(e)}")
                QMessageBox.critical(self, "置顶出错", f"错误: {str(e)}")
        else:
            # 取消置顶操作
            self.status_update.emit(f"正在取消置顶: {item_name}...")
            
            try:
                result = self.crawler.cancel_top(
                    item_id=item_id,
                    parent_id=self.current_folder_id,
                    token=self.cloud_info.get("token")
                )
                
                if result.get("success"):
                    self.status_update.emit(f"取消置顶成功")
                    # 刷新当前文件夹列表
                    if self.current_folder_id == self.cloud_info.get("rootdir"):
                        self.refresh_info()
                    else:
                        self.navigate_to_folder(self.current_folder_id, "当前文件夹")
                else:
                    self.status_update.emit(f"取消置顶失败: {result.get('error')}")
                    QMessageBox.critical(self, "取消置顶失败", f"错误: {result.get('error')}")
                    
            except Exception as e:
                self.status_update.emit(f"取消置顶出错: {str(e)}")
                QMessageBox.critical(self, "取消置顶出错", f"错误: {str(e)}")
    
    def move_item(self, file_data):
        """移动文件或文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        
        item_name = file_data.get("name", "未知")
        item_id = file_data.get("id")  # 要移动的项目ID
        
        self.status_update.emit(f"正在获取文件夹列表...")
        
        try:
            # 获取根目录下的文件夹列表
            result = self.crawler.get_folder_list_for_move(
                parent_id=self.cloud_info.get("rootdir"),
                token=self.cloud_info.get("token")
            )
            
            if not result.get("success"):
                QMessageBox.critical(
                    self,
                    "获取文件夹列表失败",
                    f"错误: {result.get('error')}"
                )
                return
            
            folders = result.get("folders", [])
            
            # 创建对话框
            from PyQt6.QtWidgets import QDialog, QVBoxLayout, QTreeWidget, QTreeWidgetItem, QDialogButtonBox
            
            dialog = QDialog(self)
            dialog.setWindowTitle(f"移动 '{item_name}' 到")
            dialog.setMinimumSize(450, 550)
            apply_theme_stylesheet(dialog, self._move_dialog_style)
            
            layout = QVBoxLayout(dialog)
            
            # 创建树形控件
            folder_tree = QTreeWidget()
            folder_tree.setHeaderLabel("选择目标文件夹")
            
            # 存储已加载的文件夹ID，避免重复加载
            loaded_folders = set()
            
            def load_subfolders(parent_item, parent_id):
                """加载子文件夹"""
                if parent_id in loaded_folders:
                    return
                loaded_folders.add(parent_id)
                
                # 移除占位项
                while parent_item.childCount() > 0:
                    child = parent_item.child(0)
                    child_data = child.data(0, Qt.ItemDataRole.UserRole) or {}
                    if child_data.get("is_placeholder"):
                        parent_item.removeChild(child)
                    else:
                        break
                
                result = self.crawler.get_folder_list_for_move(
                    parent_id=parent_id,
                    token=self.cloud_info.get("token")
                )
                
                if result.get("success"):
                    subfolders = result.get("folders", [])
                    for folder in subfolders:
                        # 跳过正在移动的项目本身
                        if folder.get("id") == item_id:
                            continue
                        
                        child_item = QTreeWidgetItem(parent_item)
                        child_item.setText(0, f"📁 {folder.get('name')}")
                        child_item.setData(0, Qt.ItemDataRole.UserRole, folder)
                        
                        # 如果有子文件夹，添加占位项以显示展开箭头
                        has_child = folder.get("hasChild") in (True, 1, "true", "1")
                        if has_child:
                            placeholder = QTreeWidgetItem(child_item)
                            placeholder.setText(0, "加载中...")
                            placeholder.setData(0, Qt.ItemDataRole.UserRole, {"is_placeholder": True})
            
            # 添加根目录选项
            root_item = QTreeWidgetItem(folder_tree)
            root_item.setText(0, "📁 根目录")
            root_item.setData(0, Qt.ItemDataRole.UserRole, {"id": self.cloud_info.get("rootdir"), "name": "根目录"})
            
            # 添加根目录下的文件夹
            for folder in folders:
                # 跳过正在移动的项目本身
                if folder.get("id") == item_id:
                    continue
                
                folder_item = QTreeWidgetItem(root_item)
                folder_item.setText(0, f"📁 {folder.get('name')}")
                folder_item.setData(0, Qt.ItemDataRole.UserRole, folder)
                
                # 如果有子文件夹，添加一个占位子项以显示展开箭头
                has_child = folder.get("hasChild") in (True, 1, "true", "1")
                if has_child:
                    placeholder = QTreeWidgetItem(folder_item)
                    placeholder.setText(0, "加载中...")
                    placeholder.setData(0, Qt.ItemDataRole.UserRole, {"is_placeholder": True})
            
            # 展开根目录
            root_item.setExpanded(True)
            loaded_folders.add(self.cloud_info.get("rootdir"))
            
            # 监听展开事件，动态加载子文件夹
            def on_item_expanded(item):
                folder_data = item.data(0, Qt.ItemDataRole.UserRole)
                if folder_data:
                    folder_id = folder_data.get("id")
                    # 检查是否有占位项（需要加载）
                    if item.childCount() > 0:
                        first_child = item.child(0)
                        child_data = first_child.data(0, Qt.ItemDataRole.UserRole) or {}
                        if child_data.get("is_placeholder"):
                            load_subfolders(item, folder_id)
            
            folder_tree.itemExpanded.connect(on_item_expanded)
            
            layout.addWidget(folder_tree)
            
            # 添加按钮
            button_box = QDialogButtonBox(
                QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
            )
            apply_theme_stylesheet(button_box, self._dialog_button_box_style)
            
            def on_accept():
                selected_items = folder_tree.selectedItems()
                if not selected_items:
                    QMessageBox.warning(dialog, "提示", "请选择目标文件夹")
                    return
                
                selected_folder = selected_items[0].data(0, Qt.ItemDataRole.UserRole)
                target_folder_id = selected_folder.get("id")
                target_folder_name = selected_folder.get("name")
                
                # 确认移动
                reply = QMessageBox.question(
                    dialog,
                    "确认移动",
                    f"确定将 '{item_name}' 移动到 '{target_folder_name}' 吗？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No
                )
                
                if reply != QMessageBox.StandardButton.Yes:
                    return
                
                dialog.accept()
                
                # 执行移动
                self.status_update.emit(f"正在移动 {item_name}...")
                
                try:
                    result = self.crawler.move_cloud_drive_item(
                        item_id=item_id,
                        target_folder_id=target_folder_id,
                        puid=self.cloud_info.get("currentPuid"),
                        token=self.cloud_info.get("token")
                    )
                    
                    if result.get("success"):
                        self.status_update.emit(f"移动成功")
                        QMessageBox.information(
                            self,
                            "移动成功",
                            f"'{item_name}' 已移动到 '{target_folder_name}'"
                        )
                        # 刷新当前文件夹列表
                        if self.current_folder_id == self.cloud_info.get("rootdir"):
                            self.refresh_info()
                        else:
                            self.navigate_to_folder(self.current_folder_id, "当前文件夹")
                    else:
                        self.status_update.emit(f"移动失败: {result.get('error')}")
                        QMessageBox.critical(
                            self,
                            "移动失败",
                            f"错误: {result.get('error')}"
                        )
                        
                except Exception as e:
                    self.status_update.emit(f"移动出错: {str(e)}")
                    QMessageBox.critical(
                        self,
                        "移动出错",
                        f"错误: {str(e)}"
                    )
            
            button_box.accepted.connect(on_accept)
            button_box.rejected.connect(dialog.reject)
            
            layout.addWidget(button_box)
            
            self.status_update.emit("请选择目标文件夹")
            dialog.exec()
            
        except Exception as e:
            self.status_update.emit(f"获取文件夹列表出错: {str(e)}")
            QMessageBox.critical(
                self,
                "获取文件夹列表出错",
                f"错误: {str(e)}"
            )
    
    def navigate_to_folder(self, folder_id, folder_name, clear_stack=False):
        """导航到指定文件夹
        
        Args:
            folder_id: 文件夹ID
            folder_name: 文件夹名称
            clear_stack: 是否清空路径栈（用于直接跳转）
        """
        if not self.cloud_info:
            return
        
        self.status_update.emit(f"正在打开 {folder_name}...")
        self.file_container.hide()
        self.loading_label.show()
        self.loading_label.setText(f"正在加载 {folder_name}...")
        
        try:
            # 获取文件夹内容
            result = self.crawler.get_file_list(
                puid=self.cloud_info.get("currentPuid"),
                enc=self.cloud_info.get("encstr"),
                parent_id=folder_id,
                token=self.cloud_info.get("token")
            )
            
            if result.get("success"):
                # 更新当前文件夹ID
                self.current_folder_id = folder_id
                
                # 更新路径栈
                if clear_stack:
                    self.path_stack = [(folder_id, folder_name)]
                else:
                    # 检查是否已经在栈中（返回上级的情况）
                    for i, (fid, fname) in enumerate(self.path_stack):
                        if fid == folder_id:
                            # 截断到该位置
                            self.path_stack = self.path_stack[:i+1]
                            break
                    else:
                        # 添加新路径
                        self.path_stack.append((folder_id, folder_name))
                
                # 更新路径导航
                self.update_path_navigation()
                
                # 显示文件列表
                self.display_file_list(result["list"])
                self.file_count_label.setText(f"共 {result.get('totalCount', len(result['list']))} 项")
                
                self.loading_label.hide()
                self.file_container.show()
                self.status_update.emit(f"已打开 {folder_name}")
            else:
                self.loading_label.setText(f"加载失败: {result.get('error', '未知错误')}")
                self.status_update.emit(f"打开文件夹失败")
                
        except Exception as e:
            self.loading_label.setText(f"加载出错: {str(e)}")
            self.status_update.emit(f"打开文件夹出错: {str(e)}")
    
    def navigate_to_root(self):
        """返回根目录"""
        if not self.cloud_info:
            return
        
        # 清空路径栈
        self.path_stack = []
        self.refresh_info()
    
    def update_path_navigation(self):
        """更新路径导航栏，显示完整路径"""
        # 清空当前路径（保留根目录按钮、stretch和右侧按钮）
        # 布局顺序：根目录按钮 | 路径元素... | stretch | 上传按钮 | 新建文件夹按钮 | 下载按钮
        
        # 找到 stretch 的位置
        stretch_index = -1
        for i in range(self.path_layout.count()):
            item = self.path_layout.itemAt(i)
            if item and item.spacerItem():
                stretch_index = i
                break
        
        # 删除根目录按钮和 stretch 之间的所有元素
        if stretch_index > 1:
            for i in range(stretch_index - 1, 0, -1):
                item = self.path_layout.takeAt(i)
                if item.widget():
                    item.widget().deleteLater()
        
        # 根据路径栈重建路径导航
        insert_pos = 1
        
        for folder_id, folder_name in self.path_stack:
            # 添加分隔符
            separator = QLabel(">")
            apply_theme_stylesheet(separator, lambda palette: f"color: {palette.text_muted}; font-size: 13px;")
            self.path_layout.insertWidget(insert_pos, separator)
            insert_pos += 1
            
            # 添加路径按钮
            is_last = (folder_id == self.path_stack[-1][0])
            
            if is_last:
                # 最后一个：显示为白色背景
                path_label = QLabel(folder_name)
                apply_theme_stylesheet(path_label, lambda palette: self._breadcrumb_style(palette, current=True))
            else:
                # 可点击：显示为蓝色链接样式
                path_label = QLabel(folder_name)
                apply_theme_stylesheet(path_label, lambda palette: self._breadcrumb_style(palette, current=False))
                path_label.setCursor(Qt.CursorShape.PointingHandCursor)
                # 绑定点击事件
                path_label.mousePressEvent = lambda e, fid=folder_id, fname=folder_name: self.navigate_to_folder(fid, fname)
            
            self.path_layout.insertWidget(insert_pos, path_label)
            insert_pos += 1
    
    def on_show(self):
        """视图显示时调用"""
        self.status_update.emit("进入云盘")
        # 自动刷新一次
        self.refresh_info()
    
    def upload_file(self):
        """上传文件（后台线程 + 进度显示）"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        if self.folder_upload_thread and self.folder_upload_thread.isRunning():
            QMessageBox.warning(self, "提示", "已有文件夹上传任务正在进行，请稍后。")
            return

        # 选择文件（支持多选）
        file_paths, _ = QFileDialog.getOpenFileNames(
            self,
            "选择要上传的文件",
            "",
            "所有文件 (*.*)"
        )

        if not file_paths:
            return

        # 创建进度对话框
        from PyQt6.QtWidgets import QProgressDialog, QPushButton

        self.progress_dialog = QProgressDialog(self)
        self.progress_dialog.setWindowTitle("上传文件")
        self.progress_dialog.setLabelText("准备上传...")
        self.progress_dialog.setCancelButtonText("取消")
        self.progress_dialog.setMinimumDuration(0)
        self.progress_dialog.setMinimum(0)
        self.progress_dialog.setMaximum(100)
        self.progress_dialog.setValue(0)
        self.progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.progress_dialog.setAutoReset(False)
        self.progress_dialog.setAutoClose(False)

        # 创建上传线程
        self.upload_thread = UploadThread(
            self.crawler,
            file_paths,
            self.cloud_info,
            self.current_folder_id
        )

        # 连接信号
        self.upload_thread.status_message.connect(self.status_update.emit)

        self.upload_thread.file_started.connect(
            lambda name, size: self.progress_dialog.setLabelText(
                f"正在上传: {name}\n大小: {self.format_file_size(size)}"
            )
        )

        self.upload_thread.file_progress.connect(
            lambda uploaded, total: self.progress_dialog.setValue(
                int(uploaded / total * 100) if total > 0 else 0
            )
        )

        self.upload_thread.file_finished.connect(self._on_single_file_finished)

        self.upload_thread.all_finished.connect(self._on_all_upload_finished)

        # 取消按钮：先断开进度信号（防止已排队的信号重新弹出对话框），再请求线程取消
        def on_upload_cancel():
            try:
                self.upload_thread.file_progress.disconnect()
            except Exception:
                pass
            self.upload_thread.cancel()

        self.progress_dialog.canceled.connect(on_upload_cancel)

        # 启动上传
        self.upload_thread.start()

    def upload_folder(self):
        """选择本地文件夹并按原目录结构上传到当前云盘目录。"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        if self.upload_thread and self.upload_thread.isRunning():
            QMessageBox.warning(self, "提示", "已有文件上传任务正在进行，请稍后。")
            return
        if self.folder_upload_thread and self.folder_upload_thread.isRunning():
            QMessageBox.warning(self, "提示", "已有文件夹上传任务正在进行，请稍后。")
            return

        local_folder = QFileDialog.getExistingDirectory(
            self,
            "选择要上传的文件夹",
            "",
        )
        if not local_folder:
            return

        from PyQt6.QtWidgets import QProgressDialog

        self.folder_upload_progress_dialog = QProgressDialog(self)
        self.folder_upload_progress_dialog.setWindowTitle("上传文件夹")
        self.folder_upload_progress_dialog.setLabelText("准备创建云盘文件夹...")
        self.folder_upload_progress_dialog.setCancelButtonText("取消")
        self.folder_upload_progress_dialog.setMinimumDuration(0)
        self.folder_upload_progress_dialog.setMinimum(0)
        self.folder_upload_progress_dialog.setMaximum(100)
        self.folder_upload_progress_dialog.setValue(0)
        self.folder_upload_progress_dialog.setWindowModality(Qt.WindowModality.WindowModal)
        self.folder_upload_progress_dialog.setAutoReset(False)
        self.folder_upload_progress_dialog.setAutoClose(False)

        self.folder_upload_thread = FolderUploadThread(
            self.crawler,
            local_folder,
            self.cloud_info,
            self.current_folder_id,
        )
        self.folder_upload_thread.status_message.connect(self.status_update.emit)
        self.folder_upload_thread.scan_finished.connect(
            self._on_folder_upload_scan_finished
        )
        self.folder_upload_thread.folder_created.connect(
            lambda path: self._on_folder_created(path)
        )
        self.folder_upload_thread.file_started.connect(
            self._on_folder_upload_file_started
        )
        self.folder_upload_thread.file_progress.connect(
            self._on_folder_upload_progress
        )
        self.folder_upload_thread.file_finished.connect(
            self._on_folder_upload_file_finished
        )
        self.folder_upload_thread.all_finished.connect(
            self._on_all_folder_upload_finished
        )
        self.folder_upload_progress_dialog.canceled.connect(
            self.folder_upload_thread.cancel
        )

        self.upload_btn.setEnabled(False)
        self.upload_folder_btn.setEnabled(False)
        self.folder_upload_progress_dialog.show()
        self.folder_upload_thread.start()

    def _on_folder_upload_scan_finished(self, total_count, total_bytes):
        self.folder_upload_total_count = total_count
        self.folder_upload_completed_count = 0
        if self.folder_upload_progress_dialog:
            self.folder_upload_progress_dialog.setLabelText(
                f"已扫描完成，共 {total_count} 个文件\n"
                f"总大小: {self.format_file_size(total_bytes)}"
            )

    def _on_folder_created(self, relative_path):
        if self.folder_upload_progress_dialog:
            self.folder_upload_progress_dialog.setLabelText(
                f"正在创建文件夹: {relative_path}\n"
                f"待上传文件: {self.folder_upload_total_count} 个"
            )

    def _on_folder_upload_file_started(self, filename, size):
        self.folder_upload_completed_count += 1
        if self.folder_upload_progress_dialog:
            self.folder_upload_progress_dialog.setValue(0)
            self.folder_upload_progress_dialog.setLabelText(
                f"正在上传 ({self.folder_upload_completed_count}/"
                f"{self.folder_upload_total_count}): {filename}\n"
                f"大小: {self.format_file_size(size)}"
            )

    def _on_folder_upload_progress(self, uploaded, total):
        if self.folder_upload_progress_dialog and total > 0:
            self.folder_upload_progress_dialog.setValue(
                int(uploaded / total * 100)
            )

    def _on_folder_upload_file_finished(self, result):
        if not self.folder_upload_progress_dialog:
            return
        if result.get("cancelled"):
            self.folder_upload_progress_dialog.setLabelText("上传已取消")
        elif not result.get("success"):
            self.folder_upload_progress_dialog.setLabelText(
                f"上传失败: {result.get('filename')}\n"
                f"{result.get('error', '')}"
            )

    def _on_all_folder_upload_finished(self, result):
        progress_dialog = self.folder_upload_progress_dialog
        if progress_dialog:
            progress_dialog.setValue(100)
            progress_dialog.close()

        self.upload_btn.setEnabled(True)
        self.upload_folder_btn.setEnabled(True)
        self.folder_upload_progress_dialog = None
        self.folder_upload_thread = None

        if result.get("folder_created"):
            if self.current_folder_id == self.cloud_info.get("rootdir"):
                self.refresh_info()
            else:
                self.navigate_to_folder(self.current_folder_id, "当前文件夹")

        success_files = result.get("success_files", [])
        failed_files = result.get("failed_files", [])
        cancelled = result.get("cancelled", False)

        if cancelled:
            self.status_update.emit(
                f"文件夹上传已取消，已完成 {len(success_files)} 个文件"
            )
        else:
            self.status_update.emit(
                f"文件夹上传完成，成功 {len(success_files)} 个，"
                f"失败 {len(failed_files)} 个"
            )

        if failed_files:
            summary_lines = [
                f"成功 {len(success_files)} 个",
                f"失败 {len(failed_files)} 个",
            ]
            if cancelled:
                summary_lines.append("（已取消）")
            summary_lines.append("")
            summary_lines.extend(
                f"{name}: {error}" for name, error in failed_files[:10]
            )
            if len(failed_files) > 10:
                summary_lines.append(
                    f"... 另外还有 {len(failed_files) - 10} 个失败项"
                )
            QMessageBox.warning(
                self,
                "文件夹上传完成",
                "\n".join(summary_lines),
            )

    def _on_single_file_finished(self, result):
        """单个文件上传完成回调"""
        if result.get("cancelled"):
            self.progress_dialog.setLabelText("上传已取消")
        elif not result.get("success"):
            # 失败时保持进度条显示，让用户看到错误
            self.progress_dialog.setLabelText(
                f"上传失败: {result.get('filename')}\n{result.get('error', '')}"
            )

    def _on_all_upload_finished(self, result):
        """全部上传完成回调"""
        self.progress_dialog.close()

        total_count = result.get("total_count", 0)
        success_files = result.get("success_files", [])
        failed_files = result.get("failed_files", [])
        cancelled = result.get("cancelled", False)

        # 刷新文件列表
        if success_files:
            if self.current_folder_id == self.cloud_info.get("rootdir"):
                self.refresh_info()
            else:
                self.navigate_to_folder(self.current_folder_id, "当前文件夹")

        if cancelled and not success_files:
            self.status_update.emit("上传已取消")
            return

        self.status_update.emit(
            f"上传完成，成功 {len(success_files)} 个，失败 {len(failed_files)} 个"
        )

        # 只有存在失败文件时才弹窗，全部成功时不弹窗
        if failed_files:
            summary_lines = [f"共选择 {total_count} 个文件", f"成功 {len(success_files)} 个", f"失败 {len(failed_files)} 个"]
            if cancelled:
                summary_lines.append("(已取消)")
            failed_text = "\n".join(f"{name}: {error}" for name, error in failed_files[:10])
            summary_lines.append("")
            summary_lines.append(failed_text)
            if len(failed_files) > 10:
                summary_lines.append(f"... 另外还有 {len(failed_files) - 10} 个失败文件")
            QMessageBox.warning(self, "上传完成", "\n".join(summary_lines))
    
    def create_folder(self):
        """新建文件夹"""
        if not self.cloud_info:
            QMessageBox.warning(self, "错误", "云盘信息未加载")
            return
        
        # 弹出输入对话框
        folder_name, ok = QInputDialog.getText(
            self,
            "新建文件夹",
            "请输入文件夹名称:",
            text="新建文件夹"
        )
        
        if not ok or not folder_name:
            return
        
        self.status_update.emit(f"正在创建文件夹 {folder_name}...")
        
        try:
            # 调用创建文件夹API
            result = self.crawler.create_cloud_drive_folder(
                parent_id=self.current_folder_id,
                folder_name=folder_name,
                token=self.cloud_info.get("token")
            )
            
            if result.get("success"):
                self.status_update.emit(f"创建成功")
                QMessageBox.information(
                    self,
                    "创建成功",
                    f"文件夹 '{folder_name}' 已创建"
                )
                # 刷新当前文件夹列表
                if self.current_folder_id == self.cloud_info.get("rootdir"):
                    self.refresh_info()
                else:
                    self.navigate_to_folder(self.current_folder_id, "当前文件夹")
            else:
                self.status_update.emit(f"创建失败: {result.get('error')}")
                QMessageBox.critical(
                    self,
                    "创建失败",
                    f"错误: {result.get('error')}"
                )
                
        except Exception as e:
            self.status_update.emit(f"创建出错: {str(e)}")
            QMessageBox.critical(
                self,
                "创建出错",
                f"错误: {str(e)}"
            )
