"""设置面板：所有参数可视化配置 + 实时预览 + 多方案管理。"""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from ..config import (
    DEFAULT_FEED_URL,
    STREAM_HIDE_CLOAK,
    STREAM_HIDE_CLOSE,
    STREAM_HIDE_GHOST,
    AppConfig,
    ConfigStore,
    ExternalFeedConfig,
    app_home,
    apply_preset,
    preset_payload,
)
from ..feeds.dmj_feed import DmjFeedError, dmj_endpoint, probe_dmj
from ..i18n import LANG_JA, LANG_ZH, get_language, set_language, tr
from .avatar import AvatarLoader
from .icon import logo_pixmap
from .preview import PreviewPane
from .renderer import (
    BUBBLE_STYLE_NEKO,
    BUBBLE_STYLE_STICKER,
    BUBBLE_STYLE_SWOOSH,
    BUBBLE_STYLE_TUCK,
    BUBBLE_STYLE_PX_FRAME,
    BUBBLE_STYLE_PX_DOTTED,
    BUBBLE_STYLE_PX_CAPSULE,
    BUBBLE_STYLE_PX_TITLE,
    BUBBLE_STYLE_PX_DARK,
    BUBBLE_STYLE_PX_TAG,
    BUBBLE_STYLE_PX_BLUE,
    BUBBLE_STYLE_PX_BLUE_TAG,
    PAID_STYLE_BAR,
    PAID_STYLE_CARD,
    PAID_STYLE_CLASSIC,
    PAID_STYLE_GLASS,
    PAID_STYLE_GLOW,
)
from .widgets import (
    ColorButton,
    SectionTitle,
    HotkeyEdit,
    SliderSpin,
    Switch,
    make_search_icon,
    section_title,
)
from .theme import system_fonts


class _NavAdapter:
    """把 QListWidget + QStackedWidget 包成 QTabWidget 的同名接口。

    设置页里原本有一堆 `self.tabs.addTab / setCurrentIndex / widget(i)`，
    换成自定义竖导航后保留这层转发，省得把每处调用都改一遍。
    """

    def __init__(self, nav: QListWidget, stack: QStackedWidget, on_changed) -> None:
        self._nav = nav
        self._stack = stack
        self._on_changed = on_changed
        self._muted = False

    def blockSignals(self, flag: bool) -> None:  # noqa: N802
        self._muted = bool(flag)

    def count(self) -> int:
        return self._stack.count()

    def currentIndex(self) -> int:  # noqa: N802
        return self._stack.currentIndex()

    def widget(self, index: int) -> QWidget | None:
        return self._stack.widget(index)

    def tabText(self, index: int) -> str:  # noqa: N802
        item = self._nav.item(index)
        return item.text() if item else ""

    def clear(self) -> None:
        while self._stack.count():
            page = self._stack.widget(0)
            self._stack.removeWidget(page)
            page.deleteLater()
        self._nav.clear()

    def addTab(self, widget: QWidget, title: str) -> int:  # noqa: N802
        index = self._stack.addWidget(widget)
        item = QListWidgetItem(str(title))
        item.setSizeHint(QSize(0, 36))
        self._nav.addItem(item)
        return index

    def setCurrentIndex(self, index: int) -> None:  # noqa: N802
        index = max(0, min(index, self._stack.count() - 1))
        self._stack.setCurrentIndex(index)
        if self._muted:
            self._nav.blockSignals(True)
            self._nav.setCurrentRow(index)
            self._nav.blockSignals(False)
        else:
            self._nav.setCurrentRow(index)
            self._on_changed(index)


class SettingsDialog(QDialog):
    applied = Signal(object)  # AppConfig
    feed_applied = Signal(str, str)
    binding_requested = Signal(str, str, str)  # DMJ URL, room id, identity code (empty to resume)
    feed_test_finished = Signal(int, bool, str, object)
    language_changed = Signal(str)

    def __init__(
        self,
        cfg: AppConfig,
        store: ConfigStore,
        avatar_loader: AvatarLoader,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg.clone()
        self._store = store
        self._loader = avatar_loader
        self._current_tab = 0
        self._profile_dirty = False
        self._dmj_status_text = ""
        self._binding_state = ("idle", "", "")
        self._binding_room_draft = self.cfg.feed.binding_room
        self._feed_draft_edited = False
        self._binding_room_edited = False
        self._active_feed = self._feed_draft()
        self._feed_probe_generation = 0
        self._feed_probe_pending = False

        self.setWindowTitle(f"{tr('app.name')} · {tr('settings.title')}")
        self.setMinimumSize(1060, 720)
        self.resize(1120, 760)
        self.setSizeGripEnabled(True)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(220)
        self._preview_timer.timeout.connect(self._refresh_preview)
        self.feed_test_finished.connect(self._on_feed_test)

        self._build()

    # ==================================================================
    # 构建
    # ==================================================================
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 12)
        root.setSpacing(10)

        title_row = QHBoxLayout()
        self.title_label = QLabel(f"{tr('app.name')} · {tr('settings.title')}")
        font = QFont()
        font.setPixelSize(18)
        font.setBold(True)
        self.title_label.setFont(font)
        title_row.addWidget(self.title_label)
        self.subtitle_label = QLabel(f"by {tr('about.author_value')}")
        self.subtitle_label.setStyleSheet("color: #8A93A6; font-size: 12px;")
        title_row.addWidget(self.subtitle_label)
        title_row.addStretch(1)
        self.active_profile_label = QLabel(self._active_profile_text())
        self.active_profile_label.setStyleSheet("color: #666;")
        title_row.addWidget(self.active_profile_label)
        root.addLayout(title_row)

        body = QHBoxLayout()
        body.setSpacing(14)

        left_col = QVBoxLayout()
        left_col.setSpacing(8)
        # 搜索：9 个标签页、22 个分组，靠翻页找项太慢，直接过滤行
        self.search_box = QLineEdit()
        self.search_box.setObjectName("searchBox")
        self.search_box.setPlaceholderText(tr("settings.search"))
        self.search_box.setClearButtonEnabled(True)
        self.search_box.addAction(make_search_icon(), QLineEdit.LeadingPosition)
        self.search_box.textChanged.connect(self._on_search)
        left_col.addWidget(self.search_box)

        # 导航用 QListWidget + QStackedWidget 自己搭：QTabWidget 放西侧会把
        # 文字整个旋转 90°，中文竖着读很难受
        content = QHBoxLayout()
        content.setSpacing(10)
        self.nav = QListWidget()
        self.nav.setObjectName("settingsNav")
        self.nav.setFixedWidth(122)
        self.nav.setFocusPolicy(Qt.NoFocus)
        self.nav.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.nav.currentRowChanged.connect(self._on_nav_changed)
        content.addWidget(self.nav)
        self.stack = QStackedWidget()
        content.addWidget(self.stack, 1)
        left_col.addLayout(content, 1)
        body.addLayout(left_col, 1)
        # 兼容旧代码里的 self.tabs 调用，全部转发到 nav + stack
        self.tabs = _NavAdapter(self.nav, self.stack, self._on_tab_changed)

        self.preview = PreviewPane(self.cfg, self._loader, self)
        body.addWidget(self.preview, 0)
        root.addLayout(body, 1)

        # 底部按钮
        buttons = QHBoxLayout()
        self.open_folder_btn = QPushButton(tr("btn.open_folder"))
        self.open_folder_btn.clicked.connect(self._open_folder)
        self.reset_btn = QPushButton(tr("btn.reset"))
        self.reset_btn.clicked.connect(self._reset_defaults)
        buttons.addWidget(self.open_folder_btn)
        buttons.addWidget(self.reset_btn)
        buttons.addStretch(1)
        self.cancel_btn = QPushButton(tr("btn.cancel"))
        self.cancel_btn.clicked.connect(self.reject)
        self.apply_btn = QPushButton(tr("btn.apply"))
        self.apply_btn.clicked.connect(self._apply_clicked)
        self.ok_btn = QPushButton(tr("btn.ok"))
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._ok_clicked)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.apply_btn)
        buttons.addWidget(self.ok_btn)
        root.addLayout(buttons)

        self._build_tabs()

    def set_stream_width(self, width: int) -> None:
        self.preview.set_stream_width(width)

    def _retranslate_chrome(self) -> None:
        """切换界面语言后刷新窗口框架上的文字（标题、底部按钮）。

        标签页由 `_build_tabs()` 整体重建，但底部按钮和标题栏不在标签页里，
        不单独刷新就会一直停在切换前的语言。
        """
        self.setWindowTitle(f"{tr('app.name')} · {tr('settings.title')}")
        self.title_label.setText(f"{tr('app.name')} · {tr('settings.title')}")
        self.subtitle_label.setText(f"by {tr('about.author_value')}")
        self.active_profile_label.setText(self._active_profile_text())
        self.open_folder_btn.setText(tr("btn.open_folder"))
        self.reset_btn.setText(tr("btn.reset"))
        self.cancel_btn.setText(tr("btn.cancel"))
        self.apply_btn.setText(tr("btn.apply"))
        self.ok_btn.setText(tr("btn.ok"))
        self.search_box.setPlaceholderText(tr("settings.search"))
        self.preview.retranslate()

    def _active_profile_text(self) -> str:
        name = self._store.active_profile
        return f"{tr('pf.current')}：{name}" if name else f"{tr('pf.current')}：—"

    def _build_tabs(self) -> None:
        self._current_tab = self.tabs.currentIndex() if self.tabs.count() else 0
        self.tabs.blockSignals(True)
        self.tabs.clear()
        self._add_page(tr("tab.connection"), self._build_connection_tab())
        self._add_page(tr("tab.appearance"), self._build_appearance_tab())
        self._add_page(tr("tab.window"), self._build_window_tab())
        self._add_page(tr("tab.filter"), self._build_filter_tab())
        self._add_page(tr("tab.hotkey"), self._build_hotkey_tab())
        self._add_page(tr("tab.profile"), self._build_profile_tab())
        self._add_page(tr("tab.about"), self._build_about_tab())
        self.tabs.setCurrentIndex(min(self._current_tab, self.tabs.count() - 1))
        self.tabs.blockSignals(False)
        self.active_profile_label.setText(self._active_profile_text())

    def _add_page(self, title: str, page: QWidget) -> None:
        self._wire_sections(page)
        self.tabs.addTab(self._wrap(page), title)

    def _wire_sections(self, page: QWidget) -> None:
        """算出每个分组标题管辖到哪一行，点标题就能收起这一组。"""
        for form in page.findChildren(QFormLayout):
            titles: list[tuple[int, SectionTitle]] = []
            for row in range(form.rowCount()):
                item = form.itemAt(row, QFormLayout.SpanningRole)
                widget = item.widget() if item else None
                if isinstance(widget, SectionTitle):
                    titles.append((row, widget))
            for i, (row, title) in enumerate(titles):
                end = titles[i + 1][0] if i + 1 < len(titles) else form.rowCount()
                title.bind_rows(form, row + 1, end)

    def _wrap(self, widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setObjectName("settingsScroll")
        # 样式表一律带 ID 选择器：不带选择器会级联到所有子控件，
        # 白色卡片和分割线会被一起刷成灰底/透明
        scroll.setStyleSheet("QScrollArea#settingsScroll { background: #f4f6fa; border: none; }")
        viewport = scroll.viewport()
        viewport.setObjectName("settingsViewport")
        viewport.setStyleSheet("QWidget#settingsViewport { background: #f4f6fa; }")
        # 卡片四周留白：页面本身是白色卡片，贴着滚动条边会看不出层次
        holder = QWidget()
        holder.setObjectName("settingsHolder")
        holder.setStyleSheet("QWidget#settingsHolder { background: transparent; }")
        box = QVBoxLayout(holder)
        box.setContentsMargins(10, 10, 10, 10)
        box.addWidget(widget)
        scroll.setWidget(holder)
        return scroll

    # ---------------- 表单辅助 ----------------
    def _page(self) -> tuple[QWidget, QFormLayout]:
        page = QWidget()
        page.setObjectName("settingsPage")
        page.setAttribute(Qt.WA_StyledBackground, True)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 4, 14, 16)
        layout.setSpacing(4)
        form = QFormLayout()
        # 标签放到控件上方：右对齐那套会把控件推到 x=250 以后，左侧留一大片空白
        form.setRowWrapPolicy(QFormLayout.WrapAllRows)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        form.setHorizontalSpacing(12)
        # 标签与自己的控件贴紧（6px），靠标签的 padding-top 把上一项推开
        form.setVerticalSpacing(6)
        layout.addLayout(form)
        layout.addStretch(1)
        return page, form

    def _set(self, section_name: str, attr: str, value: Any) -> None:
        section = getattr(self.cfg, section_name)
        setattr(section, attr, value)
        if section_name == "feed" and attr in {"url", "token"}:
            self._feed_draft_edited = True
            self.cfg.feed.binding_room = ""
            self._render_binding_status()
            if attr == "token":
                self.cfg.feed.token_user_supplied = bool(value.strip())
        self._on_changed()

    def _on_changed(self) -> None:
        self._profile_dirty = True
        self._preview_timer.start()

    def _refresh_preview(self) -> None:
        self.preview.set_config(self.cfg)
        if hasattr(self, "geometry_label"):
            self.geometry_label.setText(
                tr(
                    "win.geometry",
                    x=self.cfg.window.x,
                    y=self.cfg.window.y,
                    w=self.cfg.window.width,
                    h=self.cfg.window.height,
                )
            )

    def _add_bool(
        self, form: QFormLayout, section: str, attr: str, key: str, default_row: bool = False
    ) -> QCheckBox:
        # Switch 是 QCheckBox 子类，信号与状态接口不变，只是外观换成开关
        box = Switch(tr(key))
        box.setChecked(bool(getattr(getattr(self.cfg, section), attr)))
        box.toggled.connect(lambda value, s=section, a=attr: self._set(s, a, bool(value)))
        if default_row:
            form.addRow(box)
        else:
            form.addRow("", box)
        return box

    def _add_int(
        self,
        form: QFormLayout,
        section: str,
        attr: str,
        key: str,
        low: int,
        high: int,
        step: int = 1,
        slider: bool = False,
        suffix: str = "",
    ) -> QWidget:
        value = int(getattr(getattr(self.cfg, section), attr))
        if slider:
            widget = SliderSpin(low, high, value, step, suffix)
            widget.value_changed.connect(lambda v, s=section, a=attr: self._set(s, a, int(v)))
        else:
            widget = QSpinBox()
            widget.setRange(low, high)
            widget.setSingleStep(step)
            widget.setValue(value)
            if suffix:
                widget.setSuffix(suffix)
            widget.setMaximumWidth(160)
            widget.valueChanged.connect(lambda v, s=section, a=attr: self._set(s, a, int(v)))
        form.addRow(tr(key), widget)
        return widget

    def _add_text(
        self,
        form: QFormLayout,
        section: str,
        attr: str,
        key: str,
        password: bool = False,
        placeholder: str = "",
    ) -> QLineEdit:
        widget = QLineEdit(str(getattr(getattr(self.cfg, section), attr)))
        if password:
            widget.setEchoMode(QLineEdit.Password)
        if placeholder:
            widget.setPlaceholderText(placeholder)
        widget.textChanged.connect(lambda v, s=section, a=attr: self._set(s, a, str(v)))
        form.addRow(tr(key), widget)
        return widget

    def _add_color(self, form: QFormLayout, section: str, attr: str, key: str) -> ColorButton:
        widget = ColorButton(str(getattr(getattr(self.cfg, section), attr)))
        widget.color_changed.connect(lambda v, s=section, a=attr: self._set(s, a, str(v)))
        form.addRow(tr(key), widget)
        return widget

    def _add_combo(
        self,
        form: QFormLayout,
        section: str,
        attr: str,
        key: str,
        items: list[tuple[Any, str]],
    ) -> QComboBox:
        widget = QComboBox()
        current = getattr(getattr(self.cfg, section), attr)
        for index, (value, label) in enumerate(items):
            widget.addItem(label, value)
            if value == current:
                widget.setCurrentIndex(index)
        widget.currentIndexChanged.connect(
            lambda _i, s=section, a=attr, w=widget: self._set(s, a, w.currentData())
        )
        form.addRow(tr(key), widget)
        return widget

    @staticmethod
    def _hint(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setStyleSheet("color: #7A8595; font-size: 11px;")
        return label

    # ==================================================================
    # 各标签页
    # ==================================================================
    def _build_connection_tab(self) -> QWidget:
        page, form = self._page()
        form.addRow(section_title(tr("conn.dmj_section")))
        url_edit = self._add_text(
            form, "feed", "url", "conn.dmj_url",
            placeholder=DEFAULT_FEED_URL,
        )
        self._dmj_url_edit = url_edit
        self.dmj_status_label = QLabel(self._dmj_status_text)
        self.dmj_status_label.setTextFormat(Qt.PlainText)
        self.dmj_status_label.setWordWrap(True)
        form.addRow(tr("conn.dmj_status"), self.dmj_status_label)

        form.addRow(section_title(tr("binding.section")))
        self.binding_room_edit = QLineEdit(self._binding_room_draft)
        self.binding_room_edit.setMaxLength(19)
        self.binding_room_edit.setPlaceholderText(tr("conn.room_id"))
        self.binding_room_edit.textChanged.connect(self._binding_room_changed)
        form.addRow(tr("conn.room_id"), self.binding_room_edit)
        self.binding_anchor_edit = QLineEdit()
        self.binding_anchor_edit.setMaxLength(255)
        self.binding_anchor_edit.setEchoMode(QLineEdit.Password)
        form.addRow(tr("binding.anchor"), self.binding_anchor_edit)
        self.binding_transport_label = self._hint("")
        form.addRow("", self.binding_transport_label)
        binding_row = QHBoxLayout()
        self.binding_apply_btn = QPushButton(tr("binding.submit"))
        self.binding_apply_btn.setAutoDefault(False)
        self.binding_apply_btn.clicked.connect(lambda: self._request_binding(True))
        self.binding_resume_btn = QPushButton(tr("binding.resume"))
        self.binding_resume_btn.setAutoDefault(False)
        self.binding_resume_btn.clicked.connect(lambda: self._request_binding(False))
        binding_row.addWidget(self.binding_apply_btn)
        binding_row.addWidget(self.binding_resume_btn)
        binding_row.addStretch(1)
        form.addRow(binding_row)
        self.binding_status_label = QLabel()
        self.binding_status_label.setWordWrap(True)
        self.binding_status_label.setTextFormat(Qt.PlainText)
        self.binding_status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        form.addRow(tr("binding.status"), self.binding_status_label)
        self._render_binding_status()
        self._update_transport_hint()
        url_edit.textChanged.connect(self._update_transport_hint)

        form.addRow(section_title(tr("binding.manual")))
        token_edit = self._add_text(form, "feed", "token", "conn.dmj_token", password=True)
        self._dmj_token_edit = token_edit
        feed_row = QHBoxLayout()
        self.feed_test_btn = QPushButton(tr("conn.feed_test"))
        self.feed_test_btn.setAutoDefault(False)
        self.feed_test_btn.clicked.connect(self._test_feed)
        self.feed_connect_btn = QPushButton(tr("conn.dmj_save_connect"))
        self.feed_connect_btn.setAutoDefault(False)
        self.feed_connect_btn.clicked.connect(self._save_and_connect_feed)
        self.feed_test_label = QLabel("")
        self.feed_test_label.setTextFormat(Qt.PlainText)
        self.feed_test_label.setWordWrap(True)
        feed_row.addWidget(self.feed_test_btn)
        feed_row.addWidget(self.feed_connect_btn)
        feed_row.addWidget(self.feed_test_label, 1)
        holder = QWidget()
        holder.setLayout(feed_row)
        form.addRow("", holder)

        self._reset_feed_test()
        url_edit.textChanged.connect(self._reset_feed_test)
        token_edit.textChanged.connect(self._reset_feed_test)
        return page

    def _build_appearance_tab(self) -> QWidget:
        page, form = self._page()

        form.addRow(section_title(tr("appr.font")))
        font_combo = QComboBox()
        font_combo.setEditable(True)
        families = system_fonts()
        font_combo.addItems(families)
        if self.cfg.appearance.font_family in families:
            font_combo.setCurrentText(self.cfg.appearance.font_family)
        else:
            font_combo.setCurrentText(self.cfg.appearance.font_family)
        font_combo.currentTextChanged.connect(
            lambda text: self._set("appearance", "font_family", str(text))
        )
        form.addRow(tr("appr.font"), font_combo)
        self._add_int(form, "appearance", "font_size", "appr.font_size", 8, 96, 1, True, " px")
        self._add_bool(form, "appearance", "pixel_font", "appr.pixel_font")
        form.addRow("", self._hint(tr("appr.pixel_font_hint")))
        self._add_int(form, "appearance", "name_font_scale", "appr.name_scale", 40, 150, 1, True, " %")
        self._add_int(form, "appearance", "trans_font_scale", "appr.trans_scale", 40, 150, 1, True, " %")

        form.addRow(section_title(tr("appr.avatar_size")))
        self._add_int(form, "appearance", "avatar_size", "appr.avatar_size", 0, 96, 1, True, " px")
        self._add_bool(form, "appearance", "show_avatar", "appr.show_avatar")
        self._add_bool(form, "appearance", "show_username", "appr.show_username")
        self._add_bool(form, "appearance", "show_medal", "appr.show_medal")
        self._add_bool(form, "appearance", "show_user_level", "appr.show_user_level")
        self._add_bool(form, "appearance", "show_emotes", "appr.show_emotes")
        self._add_int(form, "appearance", "medal_scale", "appr.medal_scale", 50, 160, 5, True, " %")
        self._add_bool(form, "appearance", "guard_effect", "appr.guard_effect")
        self._add_bool(form, "appearance", "show_time", "appr.show_time")

        form.addRow(section_title(tr("appr.colors")))
        for attr, key in (
            ("text_color", "appr.text_color"),
            ("name_color", "appr.name_color"),
            ("trans_color", "appr.trans_color"),
            ("gift_color", "appr.gift_color"),
            ("sc_color", "appr.sc_color"),
            ("guard_color", "appr.guard_color"),
            ("medal_color", "appr.medal_color"),
        ):
            self._add_color(form, "appearance", attr, key)

        form.addRow(section_title(tr("appr.outline")))
        self._add_bool(form, "appearance", "outline_enabled", "appr.outline_enabled")
        self._add_color(form, "appearance", "outline_color", "appr.outline_color")
        self._add_int(form, "appearance", "outline_width", "appr.outline_width", 0, 10, 1, True, " px")

        form.addRow(section_title(tr("appr.shadow")))
        self._add_bool(form, "appearance", "shadow_enabled", "appr.shadow_enabled")
        self._add_int(form, "appearance", "shadow_offset", "appr.shadow_offset", 0, 12, 1, True, " px")
        self._add_int(form, "appearance", "shadow_alpha", "appr.shadow_alpha", 0, 255, 5, True)

        form.addRow(section_title(tr("appr.bg")))
        self._add_bool(form, "appearance", "bg_enabled", "appr.bg_enabled")
        self._add_color(form, "appearance", "bg_color", "appr.bg_color")
        self._add_int(form, "appearance", "bg_opacity", "appr.bg_opacity", 0, 100, 1, True, " %")
        self._add_combo(
            form,
            "appearance",
            "paid_style",
            "appr.paid_style",
            [
                (PAID_STYLE_GLOW, tr("paid_style.glow")),
                (PAID_STYLE_CARD, tr("paid_style.card")),
                (PAID_STYLE_GLASS, tr("paid_style.glass")),
                (PAID_STYLE_BAR, tr("paid_style.bar")),
                (PAID_STYLE_CLASSIC, tr("paid_style.classic")),
            ],
        )
        self._add_bool(form, "appearance", "paid_entry_effect", "appr.paid_entry_effect")
        self._add_int(
            form, "appearance", "paid_bg_opacity", "appr.paid_bg_opacity", 0, 100, 1, True, " %"
        )
        self._add_int(form, "appearance", "item_radius", "appr.radius", 0, 40, 1, True, " px")
        form.addRow(section_title(tr("appr.bubble_section")))
        self._add_bool(form, "appearance", "bubble_enabled", "appr.bubble")
        self._add_combo(
            form,
            "appearance",
            "bubble_style",
            "appr.bubble_style",
            [
                (BUBBLE_STYLE_SWOOSH, tr("bubble_style.swoosh")),
                (BUBBLE_STYLE_TUCK, tr("bubble_style.tuck")),
                (BUBBLE_STYLE_NEKO, tr("bubble_style.neko")),
                (BUBBLE_STYLE_STICKER, tr("bubble_style.sticker")),
                (BUBBLE_STYLE_PX_FRAME, tr("bubble_style.px_frame")),
                (BUBBLE_STYLE_PX_DOTTED, tr("bubble_style.px_dotted")),
                (BUBBLE_STYLE_PX_CAPSULE, tr("bubble_style.px_capsule")),
                (BUBBLE_STYLE_PX_TITLE, tr("bubble_style.px_title")),
                (BUBBLE_STYLE_PX_DARK, tr("bubble_style.px_dark")),
                (BUBBLE_STYLE_PX_TAG, tr("bubble_style.px_tag")),
                (BUBBLE_STYLE_PX_BLUE, tr("bubble_style.px_blue")),
                (BUBBLE_STYLE_PX_BLUE_TAG, tr("bubble_style.px_blue_tag")),
            ],
        )
        self._add_color(form, "appearance", "bubble_color", "appr.bubble_color")
        self._add_color(form, "appearance", "bubble_color_captain", "appr.bubble_color_captain")
        self._add_color(form, "appearance", "bubble_color_admiral", "appr.bubble_color_admiral")
        self._add_color(form, "appearance", "bubble_color_governor", "appr.bubble_color_governor")
        self._add_int(form, "appearance", "bubble_opacity", "appr.bubble_opacity", 0, 100, 1, True, " %")
        self._add_int(form, "appearance", "bubble_radius", "appr.bubble_radius", 0, 30, 1, True, " px")
        self._add_bool(form, "appearance", "bubble_tail", "appr.bubble_tail")

        form.addRow(section_title(tr("appr.spacing")))
        self._add_int(form, "appearance", "item_padding", "appr.padding", 0, 40, 1, True, " px")
        self._add_int(form, "appearance", "item_spacing", "appr.spacing", 0, 40, 1, True, " px")
        self._add_int(form, "appearance", "line_spacing", "appr.line_spacing", 0, 30, 1, True, " px")
        self._add_int(form, "appearance", "content_margin", "appr.margin", 0, 80, 1, True, " px")
        self._add_int(form, "appearance", "max_items", "appr.max_items", 1, 60, 1, True)
        self._add_int(form, "appearance", "scroll_speed", "appr.scroll_speed", 30, 1200, 10, True)
        self._add_bool(form, "appearance", "animate", "appr.animate")
        self._add_bool(form, "appearance", "wheel_history", "appr.wheel_history")
        self._add_bool(form, "appearance", "fade_top", "appr.fade_top")
        self._add_bool(form, "appearance", "align_right", "appr.align_right")
        return page

    def _build_window_tab(self) -> QWidget:
        page, form = self._page()
        form.addRow(section_title(tr("tab.window")))
        self._add_int(form, "window", "opacity", "win.opacity", 20, 100, 1, True, " %")
        self._add_bool(form, "window", "always_on_top", "win.always_on_top")
        self._add_bool(form, "window", "click_through", "win.click_through")
        self._add_bool(form, "window", "drag_bar", "win.drag_bar")
        form.addRow("", self._hint(tr("win.drag_bar_hint")))
        self._add_bool(form, "window", "show_in_taskbar", "win.taskbar")

        self.geometry_label = QLabel(
            tr(
                "win.geometry",
                x=self.cfg.window.x,
                y=self.cfg.window.y,
                w=self.cfg.window.width,
                h=self.cfg.window.height,
            )
        )
        self.geometry_label.setStyleSheet("color: #4A5568;")
        form.addRow("", self.geometry_label)

        reset_geo = QPushButton(tr("win.reset_geometry"))
        reset_geo.setMaximumWidth(180)
        reset_geo.clicked.connect(self._reset_geometry)
        form.addRow("", reset_geo)
        form.addRow("", self._hint(tr("win.tip")))

        form.addRow(section_title(tr("win.stream_title")))
        self._add_bool(form, "appearance", "stream_window", "win.stream_window")
        self.stream_hide_combo = self._add_combo(
            form,
            "appearance",
            "stream_hide_mode",
            "win.stream_hide_mode",
            [
                (STREAM_HIDE_CLOAK, tr("stream_hide.cloak")),
                (STREAM_HIDE_GHOST, tr("stream_hide.ghost")),
                (STREAM_HIDE_CLOSE, tr("stream_hide.close")),
            ],
        )
        self._add_color(form, "appearance", "stream_bg", "win.stream_bg")
        form.addRow("", self._hint(tr("win.stream_hint")))
        self._add_bool(form, "translation", "split_windows", "tr.split_windows")
        form.addRow("", self._hint(tr("tr.split_hint")))
        return page

    def _build_filter_tab(self) -> QWidget:
        page, form = self._page()
        form.addRow(section_title(tr("tab.filter")))
        self._add_bool(form, "behavior", "show_gifts", "flt.show_gifts")
        self._add_bool(form, "behavior", "show_super_chat", "flt.show_sc")
        self._add_bool(form, "behavior", "show_guard", "flt.show_guard")
        self._add_bool(form, "behavior", "show_enter", "flt.show_enter")
        self._add_text(form, "behavior", "block_keywords", "flt.block_keywords")
        self._add_text(form, "behavior", "block_users", "flt.block_users")
        self._add_int(form, "behavior", "min_user_level", "flt.min_level", 0, 60, 1)
        self._add_int(form, "behavior", "max_length", "flt.max_length", 20, 2000, 10)
        return page

    def _build_hotkey_tab(self) -> QWidget:
        page, form = self._page()
        form.addRow(section_title(tr("tab.hotkey")))
        self._add_bool(form, "behavior", "hotkeys_enabled", "hk.enabled")
        for attr, key in (
            ("hotkey_click_through", "hk.click_through"),
            ("hotkey_visible", "hk.visible"),
            ("hotkey_settings", "hk.settings"),
            ("hotkey_clear", "hk.clear"),
            ("hotkey_stream", "hk.stream"),
        ):
            widget = HotkeyEdit(str(getattr(self.cfg.behavior, attr)))
            widget.textChanged.connect(
                lambda text, a=attr: self._set("behavior", a, str(text))
            )
            form.addRow(tr(key), widget)
        form.addRow("", self._hint(tr("hk.note")))
        return page

    def _build_profile_tab(self) -> QWidget:
        page, form = self._page()
        form.addRow(section_title(tr("tab.profile")))
        self.profile_combo = QComboBox()
        self.profile_combo.addItems(self._store.profile_names())
        form.addRow(tr("pf.list"), self.profile_combo)

        self.profile_name_edit = QLineEdit()
        self.profile_name_edit.setPlaceholderText(tr("pf.name"))
        form.addRow(tr("pf.name"), self.profile_name_edit)

        row = QHBoxLayout()
        save_btn = QPushButton(tr("pf.save_as"))
        save_btn.clicked.connect(self._save_profile)
        load_btn = QPushButton(tr("pf.load"))
        load_btn.clicked.connect(self._load_profile)
        delete_btn = QPushButton(tr("btn.delete"))
        delete_btn.clicked.connect(self._delete_profile)
        rename_btn = QPushButton(tr("btn.rename"))
        rename_btn.clicked.connect(self._rename_profile)
        for button in (save_btn, load_btn, rename_btn, delete_btn):
            row.addWidget(button)
        row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        form.addRow("", holder)

        self.profile_status = QLabel("")
        self.profile_status.setStyleSheet("color: #2F6F4F;")
        form.addRow("", self.profile_status)
        form.addRow("", self._hint(tr("pf.hint")))

        # 预设文件：给别人用 / 用别人的，只带外观与窗口尺寸
        form.addRow(section_title(tr("pf.preset")))
        preset_row = QHBoxLayout()
        export_btn = QPushButton(tr("pf.export_preset"))
        export_btn.clicked.connect(self._export_preset)
        import_btn = QPushButton(tr("pf.import_preset"))
        import_btn.clicked.connect(self._import_preset)
        preset_row.addWidget(export_btn)
        preset_row.addWidget(import_btn)
        preset_row.addStretch(1)
        preset_holder = QWidget()
        preset_holder.setLayout(preset_row)
        form.addRow("", preset_holder)
        self.preset_status = QLabel("")
        self.preset_status.setStyleSheet("color: #2F6F4F;")
        form.addRow("", self.preset_status)
        form.addRow("", self._hint(tr("pf.preset_hint")))
        return page

    def _build_about_tab(self) -> QWidget:
        page, form = self._page()

        # 头部：角色图标 + 软件名 + 作者
        header = QWidget()
        head_layout = QHBoxLayout(header)
        head_layout.setContentsMargins(0, 6, 0, 6)
        head_layout.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(logo_pixmap(84))
        logo.setFixedSize(84, 84)
        logo.setStyleSheet("border-radius: 14px;")
        head_layout.addWidget(logo, 0, Qt.AlignTop)

        info_col = QVBoxLayout()
        info_col.setSpacing(4)
        title = QLabel(f"{tr('app.name')}  v{__version__}")
        title_font = QFont(title.font())
        title_font.setPixelSize(18)
        title_font.setBold(True)
        title.setFont(title_font)
        tagline = QLabel(tr("app.tagline"))
        tagline.setStyleSheet("color: #55617A;")
        author = QLabel(tr("about.made_with", author=tr("about.author_value")))
        author.setStyleSheet("color: #1E6FD9; font-weight: 600;")
        info_col.addWidget(title)
        info_col.addWidget(tagline)
        info_col.addWidget(author)
        info_col.addStretch(1)
        head_layout.addLayout(info_col, 1)
        form.addRow(header)

        form.addRow(tr("about.author"), QLabel(tr("about.author_value")))
        form.addRow(tr("about.version"), QLabel(__version__))
        desc = QLabel(tr("about.desc"))
        desc.setWordWrap(True)
        form.addRow("", desc)

        self.lang_combo = QComboBox()
        self.lang_combo.addItem(tr("lang.zh"), LANG_ZH)
        self.lang_combo.addItem(tr("lang.ja"), LANG_JA)
        self.lang_combo.setCurrentIndex(0 if get_language() == LANG_ZH else 1)
        self.lang_combo.currentIndexChanged.connect(self._on_language_changed)
        form.addRow(tr("ui.language"), self.lang_combo)

        form.addRow(section_title(tr("tab.hotkey")))
        shortcut = QLabel(tr("about.shortcut"))
        shortcut.setWordWrap(True)
        form.addRow("", shortcut)

        disclaimer = QLabel(tr("about.disclaimer"))
        disclaimer.setWordWrap(True)
        disclaimer.setStyleSheet("color: #7A8595;")
        form.addRow("", disclaimer)
        return page

    # ==================================================================
    # 交互
    # ==================================================================
    def _on_language_changed(self, _index: int) -> None:
        lang = self._about_lang_value()
        set_language(lang)
        self.cfg.ui.language = lang
        self.language_changed.emit(lang)
        self._retranslate_chrome()
        # 延后重建，避免在信号处理中销毁触发信号的控件
        QTimer.singleShot(0, self._build_tabs)

    def _about_lang_value(self) -> str:
        try:
            return self.lang_combo.currentData() or get_language()
        except RuntimeError:
            return get_language()

    def _binding_room_changed(self, value: str) -> None:
        self._binding_room_draft = value.strip()
        self._binding_room_edited = True
        self._render_binding_status()

    def _update_transport_hint(self) -> None:
        url = self.cfg.feed.url.strip().lower()
        key = "binding.plaintext" if url.startswith(("ws://", "http://")) else "binding.hint"
        self.binding_transport_label.setText(tr(key))

    def _request_binding(self, create: bool) -> None:
        room = self._binding_room_draft
        if not (room.isascii() and room.isdecimal() and not room.startswith("0")
                and len(room) <= 19 and int(room) <= 9223372036854775807):
            self.binding_status_label.setText(tr("binding.invalid_room"))
            self.binding_room_edit.setFocus()
            return
        anchor = self.binding_anchor_edit.text().strip() if create else ""
        if create and not (anchor and all("!" <= char <= "~" for char in anchor)):
            self.binding_status_label.setText(tr("binding.invalid_anchor"))
            self.binding_anchor_edit.setFocus()
            return
        if not self.cfg.feed.url.strip():
            self.binding_status_label.setText(tr("binding.invalid_url"))
            self._dmj_url_edit.setFocus()
            return
        self.binding_anchor_edit.clear()
        self._feed_draft_edited = False
        self._binding_room_edited = False
        self.binding_requested.emit(self.cfg.feed.url.strip(), room, anchor)

    def set_binding_status(self, state: str, room_id: str = "", application_id: str = "") -> None:
        self._binding_state = state, room_id, application_id
        self._render_binding_status()

    def _render_binding_status(self) -> None:
        state, room_id, application_id = self._binding_state
        key = "binding." + state
        text = tr(key)
        if text == key:
            text = tr("binding.error")
        if room_id:
            text = tr("binding.room_status", room=room_id, status=text)
        if application_id:
            text += "\n" + tr("binding.application_id", id=application_id)
        self.binding_status_label.setText(text)
        busy = state in {"submitting", "checking"}
        same_room = self._binding_room_draft == room_id and self.cfg.feed.binding_room == room_id
        self.binding_apply_btn.setEnabled(not busy and not (
            same_room and state in {"pending", "waiting", "ready"}
        ))
        self.binding_resume_btn.setEnabled(not busy)

    def sync_binding_feed(self, feed: ExternalFeedConfig) -> None:
        # 防止仍然打开的设置草稿在“应用”时还原旧连接。
        # 异步申请返回时，用户可能已在准备另一个连接；保留新草稿。
        if not feed.binding_room or not self._feed_draft_edited:
            self.cfg.feed.url = feed.url
            self.cfg.feed.binding_room = feed.binding_room
            self.cfg.feed.token = feed.token
            self.cfg.feed.token_user_supplied = feed.token_user_supplied
            for widget, value in ((self._dmj_url_edit, feed.url), (self._dmj_token_edit, feed.token)):
                previous = widget.blockSignals(True)
                widget.setText(value)
                widget.blockSignals(previous)
            self._feed_draft_edited = False
        if feed.binding_room and not self._binding_room_edited:
            self.binding_room_edit.setText(feed.binding_room)
            self._binding_room_edited = False
        self._render_binding_status()
        self._update_transport_hint()
        self._reset_feed_test()

    def _feed_draft(self) -> tuple[str, str]:
        return self.cfg.feed.url.strip(), self.cfg.feed.token.strip()

    def set_dmj_status(self, text: str, active_feed: tuple[str, str]) -> None:
        self._dmj_status_text = text
        self._active_feed = active_feed
        self._render_dmj_status()

    def _render_dmj_status(self) -> None:
        text = self._dmj_status_text
        if self._feed_draft() != self._active_feed:
            text = f"{text}\n{tr('conn.dmj_unsaved')}"
        self.dmj_status_label.setText(text)

    def _reset_feed_test(self) -> None:
        self._feed_probe_generation += 1
        self._render_dmj_status()
        self.feed_test_btn.setEnabled(not self._feed_probe_pending)
        self.feed_connect_btn.setEnabled(not self._feed_probe_pending)
        if self._feed_probe_pending:
            self.feed_test_label.setText(tr("conn.feed_testing"))
        else:
            self.feed_test_label.clear()

    def _test_feed(self) -> None:
        if self._feed_probe_pending:
            return
        url, token = self._feed_draft()
        generation = self._feed_probe_generation
        if not url or not token:
            detail = "invalid_config" if not url else "missing_token"
            self._on_feed_test(generation, False, detail, None)
            return
        self._feed_probe_pending = True
        self.feed_test_btn.setEnabled(False)
        self.feed_connect_btn.setEnabled(False)
        self.feed_test_label.setText(tr("conn.feed_testing"))
        self.feed_test_label.setStyleSheet("color: #4A5568;")
        worker = threading.Thread(
            target=self._run_feed_test,
            args=(generation, url, token),
            name="dmj-probe",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError:
            self._on_feed_test(generation, False, "connection_failed", None)

    def _save_and_connect_feed(self) -> None:
        url, token = self._feed_draft()
        try:
            dmj_endpoint(url, token)
        except DmjFeedError as exc:
            self._on_feed_test(
                self._feed_probe_generation, False, exc.probe_code or "invalid_config", None
            )
            return
        self.feed_test_label.clear()
        self.cfg.feed.binding_room = ""
        self.feed_applied.emit(url, token)

    def show_feed_save_error(self) -> None:
        self.feed_test_label.setText(tr("conn.dmj_save_failed"))
        self.feed_test_label.setStyleSheet("color: #B23A3A;")

    def _run_feed_test(self, generation: int, url: str, token: str) -> None:
        try:
            ok, detail, online = asyncio.run(probe_dmj(url, token))
        except Exception:  # noqa: BLE001
            ok, detail, online = False, "connection_failed", None
        try:
            self.feed_test_finished.emit(generation, ok, detail, online)
        except RuntimeError:
            pass  # 对话框已关闭

    def _on_feed_test(
        self, generation: int, ok: bool, detail: str, online: bool | None
    ) -> None:
        self._feed_probe_pending = False
        self.feed_test_btn.setEnabled(True)
        self.feed_connect_btn.setEnabled(True)
        if generation != self._feed_probe_generation:
            self.feed_test_label.clear()
            return
        if ok:
            key = "conn.dmj_probe_online" if online else "conn.dmj_probe_offline"
        else:
            key = {
                "missing_token": "status.dmj_no_token",
                "auth_failed": "status.dmj_auth_failed",
                "insecure_transport": "status.dmj_insecure_transport",
                "invalid_config": "status.dmj_invalid_config",
                "timeout": "conn.dmj_probe_timeout",
                "rate_limited": "conn.dmj_probe_rate_limited",
                "invalid_protocol": "conn.dmj_probe_invalid_protocol",
            }.get(detail, "status.dmj_connection_failed")
        self.feed_test_label.setText(tr(key))
        self.feed_test_label.setStyleSheet("color: #2F6F4F;" if ok else "color: #B23A3A;")

    def _reset_geometry(self) -> None:
        self.cfg.window.x = -1
        self.cfg.window.y = -1
        self.cfg.window.width = 560
        self.cfg.window.height = 760
        self._refresh_preview()

    def _reset_defaults(self) -> None:
        answer = QMessageBox.question(self, tr("msg.info_title"), tr("btn.reset") + "?")
        if answer != QMessageBox.Yes:
            return
        keep_lang = self.cfg.ui.language
        keep_feed = self.cfg.feed
        self.cfg = AppConfig()
        self.cfg.ui.language = keep_lang
        self.cfg.feed = keep_feed
        self._build_tabs()
        self._refresh_preview()

    def _open_folder(self) -> None:
        path = str(app_home())
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 方案 ----------------
    def _selected_profile(self) -> str:
        if self.profile_combo.count() == 0:
            return ""
        return self.profile_combo.currentText()

    def _save_profile(self) -> None:
        name = self.profile_name_edit.text().strip() or self._selected_profile()
        if not name:
            self.profile_status.setText(tr("pf.need_name"))
            return
        self._store.save_profile(name, self.cfg)
        self._refresh_profile_combo(name)
        self.profile_status.setText(tr("pf.saved", name=name))
        self.active_profile_label.setText(self._active_profile_text())

    def _load_profile(self) -> None:
        name = self._selected_profile()
        if not name:
            self.profile_status.setText(tr("msg.no_selection"))
            return
        loaded = self._store.load_profile(name)
        if loaded is None:
            return
        loaded.feed = self.cfg.feed
        self.cfg = loaded
        self._build_tabs()
        self._refresh_preview()
        self.profile_status.setText(tr("pf.loaded", name=name))
        self.active_profile_label.setText(self._active_profile_text())

    def _delete_profile(self) -> None:
        name = self._selected_profile()
        if not name:
            return
        answer = QMessageBox.question(
            self, tr("msg.info_title"), tr("msg.confirm_delete", name=name)
        )
        if answer != QMessageBox.Yes:
            return
        self._store.delete_profile(name)
        self._refresh_profile_combo()
        self.profile_status.setText(tr("pf.deleted", name=name))
        self.active_profile_label.setText(self._active_profile_text())

    def _rename_profile(self) -> None:
        old = self._selected_profile()
        new = self.profile_name_edit.text().strip()
        if not old or not new:
            return
        if self._store.rename_profile(old, new):
            self._refresh_profile_combo(new)
            self.profile_status.setText(tr("pf.saved", name=new))
        else:
            self.profile_status.setText(tr("pf.exists"))

    # ---------------- 预设文件 ----------------
    def _export_preset(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            tr("pf.export_preset"),
            str(Path.home() / "milky-preset.json"),
            tr("pf.preset_filter"),
        )
        if not path:
            return
        try:
            text = json.dumps(preset_payload(self.cfg), ensure_ascii=False, indent=2)
            Path(path).write_text(text, encoding="utf-8")
        except OSError as exc:
            QMessageBox.warning(self, tr("msg.info_title"), str(exc))
            return
        self.preset_status.setText(tr("pf.exported", path=Path(path).name))

    def _import_preset(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, tr("pf.import_preset"), str(Path.home()), tr("pf.preset_filter")
        )
        if not path:
            return
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
            count, skipped = apply_preset(self.cfg, data)
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.warning(
                self, tr("msg.info_title"), tr("pf.import_failed", error=str(exc))
            )
            return
        except ValueError as exc:
            key = f"preset.err.{exc}"
            reason = tr(key)
            QMessageBox.warning(
                self,
                tr("msg.info_title"),
                tr("pf.import_failed", error=reason if reason != key else str(exc)),
            )
            return
        # 数值全部换掉后重建表单，让每一条控件都显示新值
        self._build_tabs()
        self._refresh_preview()
        self.preset_status.setText(
            tr("pf.imported", count=count, skipped=len(skipped))
        )

    def _refresh_profile_combo(self, select: str = "") -> None:
        names = self._store.profile_names()
        self.profile_combo.clear()
        self.profile_combo.addItems(names)
        if select and select in names:
            self.profile_combo.setCurrentText(select)
        elif self._store.active_profile in names:
            self.profile_combo.setCurrentText(self._store.active_profile)

    # ---------------- 应用 ----------------
    def _ok_clicked(self) -> None:
        self._emit_applied()
        self.accept()

    def _apply_clicked(self) -> None:
        self._emit_applied()

    def _emit_applied(self) -> None:
        self.applied.emit(self.cfg.clone())

    def _on_search(self, text: str) -> None:
        """按关键词过滤字段行：命中留着，没命中的整行藏掉。

        只匹配标签与控件里已有的文字（下拉连候选项一起看），不碰配置值。
        当前页一条都不中、别的页有中时自动跳过去，省得用户自己翻。
        """
        key = (text or "").strip().lower()
        current = self.tabs.currentIndex()
        current_hits = 0
        first_other = -1

        for index in range(self.tabs.count()):
            scroll = self.tabs.widget(index)
            holder = scroll.widget() if isinstance(scroll, QScrollArea) else scroll
            page = holder.findChild(QWidget, "settingsPage") or holder
            # 分组标题不在表单行里，得单独看一眼：搜「快捷键」时命中的是标题
            titles = [
                lab.text().lower()
                for lab in page.findChildren(QLabel)
                if lab.objectName() == "sectionTitleText"
            ]
            title_hit = bool(key) and any(key in text for text in titles)

            hits = 0
            rows: list[tuple[QFormLayout, int, bool]] = []
            for form in page.findChildren(QFormLayout):
                for row in range(form.rowCount()):
                    label_item = form.itemAt(row, QFormLayout.LabelRole)
                    field_item = form.itemAt(row, QFormLayout.FieldRole)
                    parts: list[str] = []
                    if label_item and label_item.widget():
                        parts.append(label_item.widget().text())
                    widget = field_item.widget() if field_item else None
                    if isinstance(widget, QComboBox):
                        parts.append(widget.currentText())
                        parts.extend(widget.itemText(i) for i in range(widget.count()))
                    elif isinstance(widget, QLineEdit):
                        if widget.echoMode() == QLineEdit.Normal:
                            parts.append(widget.text())
                    elif isinstance(widget, QAbstractSpinBox):
                        parts.append(widget.text())
                    matched = (not key) or key in " ".join(parts).lower()
                    rows.append((form, row, matched))
                    if matched and key:
                        hits += 1

            if title_hit and hits == 0:
                # 只命中分组标题（比如搜「快捷键」）：整页放出来，别只留个标题
                for form, row, _ in rows:
                    form.setRowVisible(row, True)
                hits = len(rows)
            else:
                for form, row, matched in rows:
                    form.setRowVisible(row, matched)

            if index == current:
                current_hits = hits
            elif hits and first_other < 0:
                first_other = index

        # 当前页没命中但别处有：直接切过去，否则用户看到一片空白会以为搜索坏了
        if key and current_hits == 0 and first_other >= 0:
            self.tabs.setCurrentIndex(first_other)
            return

        if not key:
            # 清空搜索会把所有行放出来，之前收起来的分组要重新收好
            for index in range(self.tabs.count()):
                scroll = self.tabs.widget(index)
                holder = scroll.widget() if isinstance(scroll, QScrollArea) else scroll
                page = holder.findChild(QWidget, "settingsPage") or holder
                for title in page.findChildren(SectionTitle):
                    if title.collapsed:
                        title.set_collapsed(True)

    def _on_nav_changed(self, row: int) -> None:
        if row < 0 or row >= self.stack.count():
            return
        if self.stack.currentIndex() != row:
            self.stack.setCurrentIndex(row)
        self._on_tab_changed(row)

    def _on_tab_changed(self, index: int) -> None:
        self._current_tab = index
        if index == 1:
            self._refresh_preview()
