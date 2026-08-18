from __future__ import annotations

import base64
import io
import os
from pathlib import Path
from typing import Iterable

import qrcode
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from .cloudmusic_control import (
    find_executable,
    is_cdp_ready,
    launch_with_cdp,
    restart_with_cdp,
)
from .config import Config
from .cover_service import CoverService
from .autostart import disable as disable_autostart, enable as enable_autostart, is_enabled as is_autostart_enabled
from .media_session import control_playback, get_now_playing
from .models import Playlist, Track
from .netease_api import NeteaseApi
from .process_watcher import is_netease_running, running_executable
from .runtime_manager import ApiServerManager
from .worker import FunctionWorker
from .window_title_reader import read_current_track_from_title


RED = "#E84444"
TEXT = "#1E1E22"
MUTED = "#777A83"
BORDER = "#E8E8EC"
SURFACE = "#F6F6F8"
SUCCESS = "#2E9B62"
WARNING = "#D68A21"


class FloatingBall(QWidget):
    clicked = Signal()
    login_requested = Signal()
    restart_requested = Signal()
    autostart_toggle_requested = Signal()
    quit_requested = Signal()
    position_changed = Signal(int, int)

    SIZE = 72

    def __init__(self) -> None:
        super().__init__()
        self._channel_ready = False
        self._autostart_enabled = False
        self._hovered = False

        icon_path = (
            Path(__file__).resolve().parent.parent
            / "assets"
            / "floating_cat.png"
        )
        self._icon = QPixmap(str(icon_path))

        self.setFixedSize(self.SIZE, self.SIZE)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.PointingHandCursor)

        self._apply_shape_mask()

        self._press_global = QPoint()
        self._window_at_press = QPoint()
        self._dragging = False

    def _apply_shape_mask(self) -> None:
        """
        Use the PNG alpha as the window/clickable shape.

        This keeps the mascot visually non-rectangular and reduces accidental
        clicks on fully transparent corners.
        """
        if self._icon.isNull():
            self.clearMask()
            return

        scaled = self._icon.scaled(
            self.SIZE,
            self.SIZE,
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )

        x = (self.SIZE - scaled.width()) // 2
        y = (self.SIZE - scaled.height()) // 2

        # QPixmap.mask() derives a bitmap mask from alpha.
        region = QRegion(scaled.mask()).translated(x, y)

        # Keep a tiny fallback hotspot so the tray remains easy to grab/drag.
        hotspot = QRegion(self.rect().adjusted(
            self.SIZE - 18,
            self.SIZE - 18,
            -2,
            -2,
        ))
        self.setMask(region.united(hotspot))

    def set_channel_ready(self, ready: bool) -> None:
        if ready != self._channel_ready:
            self._channel_ready = ready
            self.update()

    def set_autostart_enabled(self, enabled: bool) -> None:
        self._autostart_enabled = bool(enabled)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        painter.setPen(Qt.NoPen)

        # A subtle bottom shadow so the transparent mascot stands out from the desktop.
        painter.setBrush(QColor(0, 0, 0, 34))
        painter.drawEllipse(QRectF(12, self.SIZE - 18, self.SIZE - 24, 10))

        if not self._icon.isNull():
            margin = 0.0 if self._hovered else 1.0
            target = QRectF(
                margin,
                margin,
                self.SIZE - margin * 2,
                self.SIZE - margin * 2,
            )
            painter.drawPixmap(
                target,
                self._icon,
                QRectF(
                    0,
                    0,
                    self._icon.width(),
                    self._icon.height(),
                ),
            )
        else:
            painter.setBrush(QColor(RED))
            painter.drawEllipse(QRectF(8, 8, self.SIZE - 16, self.SIZE - 16))
            painter.setPen(QColor("white"))
            font = QFont("Segoe UI Symbol", 20)
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(
                QRectF(8, 6, self.SIZE - 16, self.SIZE - 16),
                Qt.AlignCenter,
                "♪",
            )

        # Status dot remains in the lower-right corner.
        painter.setPen(QColor("#FFFFFF"))
        painter.setBrush(QColor(SUCCESS if self._channel_ready else WARNING))
        painter.drawEllipse(QRectF(self.SIZE - 15, self.SIZE - 15, 11, 11))

    def enterEvent(self, event) -> None:
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._window_at_press = self.pos()
            self._dragging = False
        elif event.button() == Qt.RightButton:
            self._context_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton:
            delta = event.globalPosition().toPoint() - self._press_global
            if delta.manhattanLength() > 4:
                self._dragging = True
            self.move(self._window_at_press + delta)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton:
            return
        if self._dragging:
            self.position_changed.emit(self.x(), self.y())
        else:
            self.clicked.emit()

    def _context_menu(self, pos: QPoint) -> None:
        menu = QMenu()

        login = QAction("扫码登录 / 重新登录", menu)
        login.triggered.connect(self.login_requested.emit)
        menu.addAction(login)

        restart = QAction("高级：重启网易云并启用精确识别", menu)
        restart.triggered.connect(self.restart_requested.emit)
        menu.addAction(restart)

        autostart_text = (
            "关闭：开机后自动等待网易云"
            if self._autostart_enabled
            else "开启：开机后自动等待网易云"
        )
        autostart = QAction(autostart_text, menu)
        autostart.triggered.connect(self.autostart_toggle_requested.emit)
        menu.addAction(autostart)

        menu.addSeparator()
        quit_action = QAction("退出收藏工具", menu)
        quit_action.triggered.connect(self.quit_requested.emit)
        menu.addAction(quit_action)

        menu.exec(pos)


class CoverLabel(QWidget):
    SIZE = 86
    RADIUS = 14

    def __init__(self) -> None:
        super().__init__()
        self._pixmap = QPixmap()
        self.setFixedSize(self.SIZE, self.SIZE)

    def clear_cover(self) -> None:
        self._pixmap = QPixmap()
        self.update()

    def set_cover_data(self, data: bytes) -> None:
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self._pixmap = pixmap
        else:
            self._pixmap = QPixmap()
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        rect = QRectF(0, 0, self.width(), self.height())
        path = QPainterPath()
        path.addRoundedRect(rect, self.RADIUS, self.RADIUS)

        painter.setClipPath(path)

        if not self._pixmap.isNull():
            # QWidget sizes are logical pixels. On a 125%/150%/200% Windows
            # display, scaling the source to only 86x86 physical pixels first
            # makes Qt enlarge it again and visibly softens the cover.
            #
            # Render at the device-pixel size instead, then mark the pixmap
            # with the corresponding DPR so Qt maps it back to logical size.
            dpr = max(1.0, float(self.devicePixelRatioF()))
            pixel_width = max(1, round(self.width() * dpr))
            pixel_height = max(1, round(self.height() * dpr))

            scaled = self._pixmap.scaled(
                pixel_width,
                pixel_height,
                Qt.KeepAspectRatioByExpanding,
                Qt.SmoothTransformation,
            )
            scaled.setDevicePixelRatio(dpr)

            source_width = self.width()
            source_height = self.height()
            painter.drawPixmap(
                QRectF(0, 0, self.width(), self.height()),
                scaled,
                QRectF(
                    max(0.0, (scaled.width() / dpr - source_width) / 2.0),
                    max(0.0, (scaled.height() / dpr - source_height) / 2.0),
                    source_width,
                    source_height,
                ),
            )
            return

        painter.fillRect(rect, QColor(RED))
        painter.setPen(QColor("white"))
        font = QFont("Segoe UI Symbol", 27)
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(rect, Qt.AlignCenter, "♪")


class MediaControlButton(QPushButton):
    """Small player button with hand-drawn vector icon (never an emoji)."""

    def __init__(self, action: str, tooltip: str) -> None:
        super().__init__("")
        self.action = action
        self.setObjectName("mediaControl")
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def paintEvent(self, event) -> None:
        # Let QSS draw the rounded button background/border first.
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        color = QColor("#343740" if self.isEnabled() else "#B5B7BE")
        painter.setPen(QPen(color, 2.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(color)

        cx = self.width() / 2.0
        cy = self.height() / 2.0

        if self.action == "previous":
            # |◀
            painter.drawLine(QPointF(cx - 10, cy - 8), QPointF(cx - 10, cy + 8))
            triangle = QPolygonF([
                QPointF(cx + 7, cy - 9),
                QPointF(cx - 5, cy),
                QPointF(cx + 7, cy + 9),
            ])
            painter.drawPolygon(triangle)

        elif self.action == "next":
            # ▶|
            triangle = QPolygonF([
                QPointF(cx - 7, cy - 9),
                QPointF(cx + 5, cy),
                QPointF(cx - 7, cy + 9),
            ])
            painter.drawPolygon(triangle)
            painter.drawLine(QPointF(cx + 10, cy - 8), QPointF(cx + 10, cy + 8))

        else:
            # Play/Pause toggle: a compact play triangle + two pause bars.
            play = QPolygonF([
                QPointF(cx - 10, cy - 8),
                QPointF(cx - 1, cy),
                QPointF(cx - 10, cy + 8),
            ])
            painter.drawPolygon(play)
            painter.drawLine(QPointF(cx + 4, cy - 7), QPointF(cx + 4, cy + 7))
            painter.drawLine(QPointF(cx + 9, cy - 7), QPointF(cx + 9, cy + 7))

class PlaylistButton(QPushButton):
    def __init__(self, playlist: Playlist, recent: bool = False) -> None:
        super().__init__()
        self.playlist = playlist
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("playlistRow")
        self.setText(
            ("最近  ·  " if recent else "")
            + playlist.name
            + (f"   ·   {playlist.track_count} 首" if playlist.track_count else "")
        )


class PlaylistPopup(QFrame):
    # NetEase playlist IDs can exceed the signed 32-bit range used by
    # PySide's Signal(int). Keep the Python integer as an object instead.
    playlist_selected = Signal(object, str)
    playback_requested = Signal(str)
    login_requested = Signal()
    refresh_requested = Signal()
    restart_requested = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowFlags(Qt.Popup | Qt.FramelessWindowHint)
        self.setObjectName("popup")
        # Large centered picker: the playlist list is the primary surface.
        self.setMinimumWidth(560)
        self.setMaximumWidth(680)
        self.setMinimumHeight(620)
        self.setMaximumHeight(840)
        self.resize(620, 740)

        self._playlists: list[Playlist] = []
        self._recent_ids: list[int] = []
        self._saved_scroll_value = 0

        self.setStyleSheet(f"""
            QFrame#popup {{
                background: #FFFFFF;
                border: 1px solid {BORDER};
                border-radius: 18px;
            }}
            QLabel#eyebrow {{
                color: {MUTED};
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel#songTitle {{
                color: {TEXT};
                font-size: 21px;
                font-weight: 700;
            }}
            QLabel#artist {{
                color: {MUTED};
                font-size: 13px;
            }}
            QLabel#section {{
                color: {TEXT};
                font-size: 12px;
                font-weight: 700;
            }}
            QLabel#status {{
                color: {MUTED};
                font-size: 11px;
            }}
            QLineEdit {{
                background: {SURFACE};
                border: 1px solid transparent;
                border-radius: 10px;
                padding: 10px 13px;
                color: {TEXT};
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border: 1px solid #D9D9DF;
                background: #FFFFFF;
            }}
            QPushButton#playlistRow {{
                background: transparent;
                color: {TEXT};
                border: none;
                border-radius: 10px;
                padding: 12px 14px;
                text-align: left;
                font-size: 12px;
            }}
            QPushButton#playlistRow:hover {{
                background: {SURFACE};
            }}
            QPushButton#primary {{
                background: {RED};
                color: white;
                border: none;
                border-radius: 10px;
                padding: 9px 12px;
                font-weight: 700;
            }}
            QPushButton#secondary {{
                background: {SURFACE};
                color: {TEXT};
                border: none;
                border-radius: 10px;
                padding: 8px 11px;
            }}
            QPushButton#mediaControl {{
                background: #FFFFFF;
                color: {TEXT};
                border: 1px solid #E2E3E8;
                border-radius: 12px;
                min-width: 42px;
                max-width: 42px;
                min-height: 40px;
                max-height: 40px;
                font-size: 17px;
                font-weight: 700;
            }}
            QPushButton#mediaControl:hover {{ background: #F0F1F5; border-color: #D4D6DD; }}
            QPushButton#mediaControl:pressed {{ background: #E7E9EF; }}
            QPushButton#mediaControl:disabled {{ color: #B5B7BE; background: #F4F4F6; }}
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(12)

        top = QHBoxLayout()
        title = QLabel("收藏当前音乐")
        title.setObjectName("eyebrow")
        top.addWidget(title)
        top.addStretch(1)

        self.refresh_button = QPushButton("重新读取")
        self.refresh_button.setObjectName("secondary")
        self.refresh_button.clicked.connect(self.refresh_requested.emit)
        top.addWidget(self.refresh_button)
        outer.addLayout(top)

        song_card = QFrame()
        song_card.setStyleSheet(
            f"QFrame {{ background:{SURFACE}; border:none; border-radius:14px; }}"
        )
        song_layout = QHBoxLayout(song_card)
        song_layout.setContentsMargins(16, 15, 16, 15)
        song_layout.setSpacing(16)

        self.cover = CoverLabel()
        song_layout.addWidget(self.cover)

        song_text = QVBoxLayout()
        song_text.setSpacing(3)
        self.song_title = QLabel("正在读取当前歌曲…")
        self.song_title.setObjectName("songTitle")
        self.song_title.setWordWrap(True)
        self.artist = QLabel("")
        self.artist.setObjectName("artist")
        self.artist.setWordWrap(True)
        song_text.addWidget(self.song_title)
        song_text.addWidget(self.artist)
        song_layout.addLayout(song_text, 1)

        controls = QHBoxLayout()
        controls.setSpacing(8)

        self.previous_button = MediaControlButton("previous", "上一首")
        self.previous_button.clicked.connect(
            lambda: self.playback_requested.emit("previous")
        )
        controls.addWidget(self.previous_button)

        self.toggle_button = MediaControlButton("toggle", "播放 / 暂停")
        self.toggle_button.clicked.connect(
            lambda: self.playback_requested.emit("toggle")
        )
        controls.addWidget(self.toggle_button)

        self.next_button = MediaControlButton("next", "下一首")
        self.next_button.clicked.connect(
            lambda: self.playback_requested.emit("next")
        )
        controls.addWidget(self.next_button)

        song_layout.addLayout(controls)

        outer.addWidget(song_card)

        self.repair_frame = QFrame()
        repair_layout = QHBoxLayout(self.repair_frame)
        repair_layout.setContentsMargins(0, 0, 0, 0)
        self.repair_label = QLabel("")
        self.repair_label.setObjectName("status")
        self.repair_label.setWordWrap(True)
        repair_layout.addWidget(self.repair_label, 1)
        self.repair_button = QPushButton("重启并启用识别")
        self.repair_button.setObjectName("secondary")
        self.repair_button.clicked.connect(self.restart_requested.emit)
        repair_layout.addWidget(self.repair_button)
        self.repair_frame.hide()
        outer.addWidget(self.repair_frame)

        section_row = QHBoxLayout()
        section = QLabel("选择歌单")
        section.setObjectName("section")
        section_row.addWidget(section)
        section_row.addStretch(1)
        self.login_button = QPushButton("扫码登录")
        self.login_button.setObjectName("primary")
        self.login_button.clicked.connect(self.login_requested.emit)
        self.login_button.hide()
        section_row.addWidget(self.login_button)
        outer.addLayout(section_row)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索歌单")
        self.search.textChanged.connect(self._rebuild_rows)
        outer.addWidget(self.search)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll.setMinimumHeight(360)
        self.scroll.setMaximumHeight(1000)

        self.rows_host = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(2)
        self.rows_layout.addStretch(1)
        self.scroll.setWidget(self.rows_host)
        outer.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self._row_buttons: list[PlaylistButton] = []

    def reset_for_open(self) -> None:
        self.cover.clear_cover()
        self.song_title.setText("正在读取当前歌曲…")
        self.artist.setText("")
        self.status.setText("正在准备…")
        self.repair_frame.hide()
        self.login_button.hide()
        self.refresh_button.setEnabled(True)
        self.set_playback_busy(False)

    def set_track(self, track: Track) -> None:
        self.song_title.setText(track.title or "未知歌曲")
        detail = track.artist or "未知歌手"
        if track.album:
            detail += f"  ·  {track.album}"
        self.artist.setText(detail)
        self.repair_frame.hide()

    def set_cover_data(self, data: bytes) -> None:
        self.cover.set_cover_data(data)

    def set_playback_busy(self, busy: bool) -> None:
        enabled = not bool(busy)
        self.previous_button.setEnabled(enabled)
        self.toggle_button.setEnabled(enabled)
        self.next_button.setEnabled(enabled)

    def set_track_error(self, message: str, can_repair: bool = True) -> None:
        self.song_title.setText("未读取到当前歌曲")
        self.artist.setText("请确认网易云正在播放音乐")

        # Always surface the real diagnostic text. Previously the entire frame
        # was hidden once CDP was ready, which made internal compatibility
        # failures look like a generic "未读取到当前歌曲".
        self.repair_label.setText(message)
        self.repair_button.setVisible(can_repair)
        self.repair_frame.setVisible(True)

    def set_login_needed(self, message: str = "首次使用需要扫码登录一次。") -> None:
        self.login_button.show()
        self.status.setText(message)

    def set_status(self, text: str) -> None:
        self.status.setText(text)

    def set_playlists(self, playlists: list[Playlist], recent_ids: list[int]) -> None:
        self._playlists = list(playlists)
        self._recent_ids = list(recent_ids)
        self.login_button.hide()
        self.status.setText(
            "点击歌单即可收藏。"
            if playlists else
            "没有找到可写入的自建歌单。"
        )
        self._rebuild_rows()

    def _clear_rows(self) -> None:
        for button in self._row_buttons:
            self.rows_layout.removeWidget(button)
            button.deleteLater()
        self._row_buttons.clear()

    def _rebuild_rows(self) -> None:
        previous_scroll = self.scroll.verticalScrollBar().value()
        self._clear_rows()
        query = self.search.text().strip().casefold()

        ordered = sorted(
            self._playlists,
            key=lambda p: (
                self._recent_ids.index(p.id)
                if p.id in self._recent_ids
                else 9999,
                p.name.casefold(),
            ),
        )

        for playlist in ordered:
            if query and query not in playlist.name.casefold():
                continue
            button = PlaylistButton(
                playlist,
                recent=playlist.id in self._recent_ids,
            )
            button.clicked.connect(
                lambda checked=False, p=playlist:
                self._select_playlist(p)
            )
            self.rows_layout.insertWidget(self.rows_layout.count() - 1, button)
            self._row_buttons.append(button)

        self._saved_scroll_value = previous_scroll
        QTimer.singleShot(0, self._restore_scroll_position)

    def _remember_scroll_position(self) -> None:
        self._saved_scroll_value = self.scroll.verticalScrollBar().value()

    def _restore_scroll_position(self) -> None:
        bar = self.scroll.verticalScrollBar()
        value = max(0, min(self._saved_scroll_value, bar.maximum()))
        bar.setValue(value)

    def _select_playlist(self, playlist: Playlist) -> None:
        self._remember_scroll_position()

        # Give immediate visual feedback before any network work starts.
        self.set_status(f"准备收藏到「{playlist.name}」…")
        self.playlist_selected.emit(playlist.id, playlist.name)

    def set_busy(self, busy: bool) -> None:
        self.refresh_button.setDisabled(busy)
        self.login_button.setDisabled(busy)
        self.repair_button.setDisabled(busy)
        for button in self._row_buttons:
            button.setDisabled(busy)

        QTimer.singleShot(0, self._restore_scroll_position)
        QTimer.singleShot(60, self._restore_scroll_position)


class QrLoginDialog(QDialog):
    login_success = Signal()

    def __init__(self, api: NeteaseApi, pool: QThreadPool, parent=None) -> None:
        super().__init__(parent)
        self.api = api
        self.pool = pool
        self.key = ""
        self._checking = False
        self._qr_worker = None
        self._check_worker = None

        self.setWindowTitle("网易云扫码登录")
        self.setFixedSize(380, 470)
        self.setStyleSheet(f"""
            QDialog {{ background:#FFFFFF; }}
            QLabel#title {{ font-size:18px; font-weight:700; color:{TEXT}; }}
            QLabel#hint {{ font-size:12px; color:{MUTED}; }}
            QPushButton {{
                background:{SURFACE};
                border:none;
                border-radius:10px;
                padding:9px 12px;
            }}
        """)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 22, 28, 22)
        layout.setSpacing(12)

        title = QLabel("使用网易云音乐 App 扫码")
        title.setObjectName("title")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)

        hint = QLabel("仅用于获取“收藏到歌单”权限，Cookie 会用 Windows DPAPI 加密后保存在本项目 data 目录。")
        hint.setObjectName("hint")
        hint.setAlignment(Qt.AlignCenter)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.qr = QLabel("正在生成二维码…")
        self.qr.setAlignment(Qt.AlignCenter)
        self.qr.setFixedSize(270, 270)
        layout.addWidget(self.qr, alignment=Qt.AlignCenter)

        self.status = QLabel("请稍候…")
        self.status.setObjectName("hint")
        self.status.setAlignment(Qt.AlignCenter)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        refresh = QPushButton("刷新二维码")
        refresh.clicked.connect(self.begin)
        layout.addWidget(refresh)

        self.timer = QTimer(self)
        self.timer.setInterval(1400)
        self.timer.timeout.connect(self._check)

        QTimer.singleShot(60, self.begin)

    def begin(self) -> None:
        self.timer.stop()
        self.key = ""
        self._checking = False
        self.status.setText("正在生成二维码…")

        self._qr_worker = FunctionWorker(self.api.create_qr_login)
        self._qr_worker.signals.result.connect(self._on_qr)
        self._qr_worker.signals.error.connect(self._on_error)
        self._qr_worker.signals.finished.connect(
            lambda: setattr(self, "_qr_worker", None)
        )
        self.pool.start(self._qr_worker)

    def _on_qr(self, data: dict) -> None:
        self.key = str(data.get("key") or "")
        qrimg = str(data.get("qrimg") or "")
        qrurl = str(data.get("qrurl") or "")

        pixmap = QPixmap()
        if qrimg.startswith("data:image") and "," in qrimg:
            try:
                pixmap.loadFromData(base64.b64decode(qrimg.split(",", 1)[1]))
            except Exception:
                pass

        if pixmap.isNull() and qrurl:
            image = qrcode.make(qrurl)
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            pixmap.loadFromData(buffer.getvalue())

        if pixmap.isNull():
            self._on_error("二维码生成失败。")
            return

        self.qr.setPixmap(
            pixmap.scaled(260, 260, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )
        self.status.setText("等待扫码…")
        self.timer.start()

    def _check(self) -> None:
        if not self.key or self._checking:
            return

        self._checking = True
        self._check_worker = FunctionWorker(self.api.check_qr_login, self.key)
        self._check_worker.signals.result.connect(self._on_check)
        self._check_worker.signals.error.connect(self._on_check_error)
        self._check_worker.signals.finished.connect(self._on_check_finished)
        self.pool.start(self._check_worker)

    def _on_check_finished(self) -> None:
        self._checking = False
        self._check_worker = None

    def _on_check(self, data: dict) -> None:
        self._checking = False
        code = int(data.get("code") or 0)

        if code == 800:
            self.timer.stop()
            self.status.setText("二维码已过期，请刷新。")
        elif code == 801:
            self.status.setText("等待扫码…")
        elif code == 802:
            self.status.setText("已扫码，请在手机上确认。")
        elif code == 803:
            self.timer.stop()
            self.status.setText("登录成功 ✓")
            self.login_success.emit()
            QTimer.singleShot(550, self.accept)
        else:
            self.status.setText(str(data.get("message") or f"等待登录（{code}）"))

    def _on_check_error(self, message: str) -> None:
        self._checking = False
        self.status.setText(message)

    def _on_error(self, message: str) -> None:
        self.timer.stop()
        self.status.setText(message)


class AppController:
    def __init__(self, app: QApplication) -> None:
        self.app = app
        self.config = Config()
        self.api = NeteaseApi(self.config)
        self.api_server = ApiServerManager(self.config)
        self.cover_service = CoverService(self.api)
        self.pool = QThreadPool.globalInstance()

        self.ball = FloatingBall()
        self.popup = PlaylistPopup()

        self.track: Track | None = None
        self._cover_request_key = ""

        self._prefetch_track: Track | None = None
        self._prefetch_track_key = ""
        self._prefetch_cover_data = b""

        self.playlists: list[Playlist] = []
        self.api_ready = False
        self._api_worker = None

        # Keep every background worker alive until its finished signal fires.
        self._workers: set[FunctionWorker] = set()
        self._netease_boot_worker = None
        self._netease_boot_error = ""

        self.ball.clicked.connect(self.open_popup)
        self.ball.login_requested.connect(self.open_login)
        self.ball.restart_requested.connect(self.restart_netease)
        self.ball.autostart_toggle_requested.connect(self.toggle_autostart)
        self.ball.quit_requested.connect(self.quit)
        self.ball.position_changed.connect(self.config.set_ball_position)

        self.popup.playlist_selected.connect(self.add_to_playlist)
        self.popup.playback_requested.connect(self.handle_playback)
        self.popup.login_requested.connect(self.open_login)
        self.popup.refresh_requested.connect(self.refresh_popup)
        self.popup.restart_requested.connect(self.restart_netease)

        self.ball.set_autostart_enabled(is_autostart_enabled())

        self._restore_ball_position()

        self.process_timer = QTimer()
        self.process_timer.setInterval(1200)
        self.process_timer.timeout.connect(self.refresh_process_state)
        self.process_timer.start()

        self._start_api_background()
        QTimer.singleShot(300, self._initial_netease_launch)
        self.refresh_process_state()

    def _restore_ball_position(self) -> None:
        x = self.config.data.get("ball_x")
        y = self.config.data.get("ball_y")

        if isinstance(x, int) and isinstance(y, int):
            self.ball.move(x, y)
            return

        area = QApplication.primaryScreen().availableGeometry()
        self.ball.move(
            area.right() - FloatingBall.SIZE - 28,
            area.bottom() - FloatingBall.SIZE - 70,
        )

    def _run_worker(self, worker: FunctionWorker) -> FunctionWorker:
        """Start a worker while keeping a strong Python reference."""
        self._workers.add(worker)

        def release() -> None:
            self._workers.discard(worker)

        worker.signals.finished.connect(release)
        self.pool.start(worker)
        return worker

    def _start_api_background(self) -> None:
        self._api_worker = FunctionWorker(self.api_server.start)
        self._api_worker.signals.result.connect(self._on_api_ready)
        self._api_worker.signals.error.connect(self._on_api_error)
        self._run_worker(self._api_worker)

    def _on_api_ready(self, result=None) -> None:
        self.api_ready = True
        self._api_worker = None

    def _on_api_error(self, message: str) -> None:
        self.api_ready = False
        self._api_worker = None
        # Do not interrupt startup with a modal dialog. Surface it when the
        # user opens the popup/login panel.
        self._api_error_message = message

    def _initial_netease_launch(self) -> None:
        """
        Non-invasive startup policy.

        Primary UX:
            normal CloudMusic shortcut -> startup watcher -> floating ball

        Never terminate or restart an already-running CloudMusic just to obtain
        CDP. The current-song reader can use the CloudMusic window title.
        """
        if not self.config.auto_launch_netease:
            return

        if is_netease_running():
            exe = running_executable()
            if exe:
                self.config.set_cloudmusic_exe(exe)

        self._netease_boot_error = ""
        return
    def _on_boot_netease_ready(self, result=None) -> None:
        self._netease_boot_error = ""
        self.ball.set_channel_ready(True)

    def _on_boot_netease_error(self, message: str) -> None:
        self._netease_boot_error = message

    def refresh_process_state(self) -> None:
        running = is_netease_running()
        if running:
            exe = running_executable()
            if exe:
                self.config.set_cloudmusic_exe(exe)

            # Normal CloudMusic launch is now a supported recognition mode.
            self.ball.set_channel_ready(True)
            if not self.ball.isVisible():
                self.ball.show()
                self.ball.raise_()

            self._prefetch_now_playing()
        else:
            self._prefetch_track = None
            self._prefetch_track_key = ""
            self._prefetch_cover_data = b""
            self.popup.hide()
            self.ball.hide()

    def _prefetch_now_playing(self) -> None:
        if not self.api_ready:
            return

        try:
            track = read_current_track_from_title()
        except Exception:
            return

        key = f"{track.title}|{track.artist}"
        if not key.strip("|") or key == self._prefetch_track_key:
            return

        self._prefetch_track = track
        self._prefetch_track_key = key
        self._prefetch_cover_data = b""

        worker = FunctionWorker(self.cover_service.fetch, track)
        worker.signals.result.connect(
            lambda data, request_key=key:
                self._on_prefetched_cover(request_key, data)
        )
        self._run_worker(worker)

    def _on_prefetched_cover(
        self,
        request_key: str,
        data: bytes,
    ) -> None:
        if request_key != self._prefetch_track_key:
            return

        if isinstance(data, (bytes, bytearray)) and data:
            self._prefetch_cover_data = bytes(data)

    def _position_popup(self) -> None:
        # Center on the monitor where the floating ball lives.
        # availableGeometry excludes the Windows taskbar and reserved areas.
        screen = (
            QApplication.screenAt(self.ball.geometry().center())
            or QApplication.primaryScreen()
        )
        area = screen.availableGeometry()

        target_width = min(640, max(560, int(area.width() * 0.42)))
        target_height = min(780, max(640, int(area.height() * 0.80)))

        self.popup.resize(target_width, target_height)

        x = area.left() + (area.width() - target_width) // 2
        y = area.top() + (area.height() - target_height) // 2
        self.popup.move(x, y)

    def open_popup(self) -> None:
        self.popup.reset_for_open()

        if self._prefetch_track is not None:
            self.track = self._prefetch_track
            self.popup.set_track(self._prefetch_track)

            if self._prefetch_cover_data:
                self.popup.set_cover_data(self._prefetch_cover_data)

        if self.playlists:
            self.popup.set_playlists(
                self.playlists,
                self.config.recent_playlist_ids(),
            )
        elif not self.config.get_cookie():
            self.popup.set_login_needed()

        self._position_popup()
        self.popup.show()
        self.popup.raise_()

        self.refresh_popup()

    def refresh_popup(self) -> None:
        self._load_track()
        if self.config.get_cookie() and self.api_ready:
            self._load_playlists()
        elif not self.config.get_cookie():
            self.popup.set_login_needed()
        elif not self.api_ready:
            self.popup.set_status("收藏服务正在启动，请稍候几秒…")

    def _load_track(self) -> None:
        worker = FunctionWorker(get_now_playing, self.config)
        worker.signals.result.connect(self._on_track)
        worker.signals.error.connect(self._on_track_error)
        self._run_worker(worker)

    def _on_track(self, track: Track) -> None:
        self.track = track
        self.popup.set_track(track)
        self._load_cover(track)

    def _load_cover(self, track: Track) -> None:
        # Artwork is intentionally a second-stage, non-blocking task. Song
        # text and playlists are already visible before this worker finishes.
        key = f"{track.netease_id or ''}|{track.title}|{track.artist}"
        self._cover_request_key = key

        worker = FunctionWorker(self.cover_service.fetch, track)
        worker.signals.result.connect(
            lambda data, request_key=key:
                self._on_cover(request_key, data)
        )
        self._run_worker(worker)

    def _on_cover(self, request_key: str, data: bytes) -> None:
        # Ignore a late response from a song that is no longer current.
        if request_key != self._cover_request_key:
            return

        if isinstance(data, (bytes, bytearray)) and data:
            self.popup.set_cover_data(bytes(data))

    def _on_track_error(self, message: str) -> None:
        self.track = None

        if self._netease_boot_error and "尚未监听" in message:
            message = f"{message} 自动启动信息：{self._netease_boot_error}"

        self.popup.set_track_error(
            message,
            can_repair=False,
        )

    def _load_playlists(self) -> None:
        self.popup.set_status("正在加载你的歌单…")
        worker = FunctionWorker(self.api.playlists)
        worker.signals.result.connect(self._on_playlists)
        worker.signals.error.connect(self._on_playlist_error)
        self._run_worker(worker)

    def _on_playlists(self, playlists: list[Playlist]) -> None:
        self.playlists = list(playlists)
        self.popup.set_playlists(
            self.playlists,
            self.config.recent_playlist_ids(),
        )

    def _on_playlist_error(self, message: str) -> None:
        if "登录" in message or "失效" in message:
            self.config.clear_cookie()
            self.popup.set_login_needed(message)
        else:
            self.popup.set_status(message)

    def open_login(self) -> None:
        if not self.api_ready:
            if self._api_worker is None:
                self._start_api_background()
            QMessageBox.information(
                self.ball,
                "收藏服务正在启动",
                "本地收藏服务还在启动，请稍候几秒后再试。",
            )
            return

        dialog = QrLoginDialog(self.api, self.pool, self.ball)
        dialog.login_success.connect(self._after_login)
        dialog.exec()

    def _after_login(self) -> None:
        self.playlists = []
        self._load_playlists()

    def restart_netease(self) -> None:
        reply = QMessageBox.question(
            self.ball,
            "重启网易云",
            "为了读取当前歌曲，需要以本地识别模式启动网易云。\n"
            "是否现在关闭并重新启动网易云音乐？",
        )
        if reply != QMessageBox.Yes:
            return

        self.popup.set_busy(True)
        self.popup.set_status("正在重启网易云并启用歌曲识别…")

        worker = FunctionWorker(restart_with_cdp, self.config)
        worker.signals.result.connect(self._on_restart_success)
        worker.signals.error.connect(self._on_restart_error)
        worker.signals.finished.connect(lambda: self.popup.set_busy(False))
        self._run_worker(worker)

    def _on_restart_success(self, result=None) -> None:
        self.ball.set_channel_ready(True)
        self.popup.set_status("歌曲识别已启用 ✓")
        QTimer.singleShot(800, self.refresh_popup)

    def _on_restart_error(self, message: str) -> None:
        self.popup.set_status(message)

    def handle_playback(self, action: str) -> None:
        labels = {"previous": "上一首", "toggle": "播放 / 暂停", "next": "下一首"}
        self.popup.set_playback_busy(True)
        self.popup.set_status(f"正在执行：{labels.get(action, action)}…")
        worker = FunctionWorker(control_playback, action)
        worker.signals.result.connect(lambda _result=None, requested=action: self._on_playback_success(requested))
        worker.signals.error.connect(self._on_playback_error)
        worker.signals.finished.connect(lambda: self.popup.set_playback_busy(False))
        self._run_worker(worker)

    def _on_playback_success(self, action: str) -> None:
        if action == "toggle":
            self.popup.set_status("播放状态已切换。")
            return
        self.popup.set_status("已切换上一首。" if action == "previous" else "已切换下一首。")
        QTimer.singleShot(260, self._load_track)
        QTimer.singleShot(700, self._prefetch_now_playing)

    def _on_playback_error(self, message: str) -> None:
        self.popup.set_status(f"播放控制失败：{message}")

    def add_to_playlist(self, playlist_id: object, playlist_name: str) -> None:
        try:
            playlist_id = int(playlist_id)
        except (TypeError, ValueError, OverflowError):
            self.popup.set_status("歌单 ID 无效，无法执行收藏。")
            return

        if self.track is None:
            self.popup.set_status("还没有读取到当前歌曲。")
            return
        if not self.api_ready:
            self.popup.set_status("收藏服务尚未就绪。")
            return

        self.popup.set_busy(True)
        self.popup.set_status(f"正在收藏到「{playlist_name}」…")

        worker = FunctionWorker(
            self.api.add_to_playlist,
            playlist_id,
            self.track,
        )
        worker.signals.result.connect(
            lambda result, pid=playlist_id, name=playlist_name:
            self._on_added(pid, name, result)
        )
        worker.signals.error.connect(self._on_add_error)
        worker.signals.finished.connect(lambda: self.popup.set_busy(False))
        self._run_worker(worker)

    def _on_added(self, playlist_id: int, playlist_name: str, result: dict) -> None:
        self.config.remember_playlist(playlist_id)

        resolution = result.get("resolution")
        if resolution in ("search", "search-retry"):
            self.popup.set_status(
                f"✓ 已收藏到「{playlist_name}」 · 已自动校正歌曲 ID"
            )
        else:
            self.popup.set_status(f"✓ 已收藏到「{playlist_name}」")

        # Drop the cached list so next open gets fresh counts/permissions.
        self.playlists = []
        QTimer.singleShot(1500, self.popup.hide)

    def _on_add_error(self, message: str) -> None:
        self.popup.set_status(message)

    def toggle_autostart(self) -> None:
        try:
            if is_autostart_enabled():
                disable_autostart()
                enabled = False
                message = "已关闭开机联动。"
            else:
                enable_autostart()
                enabled = True
                message = (
                    "已开启开机联动。下次登录 Windows 后，工具会静默等待；"
                    "当你打开网易云音乐时再自动启动收藏球。"
                )

            self.ball.set_autostart_enabled(enabled)
            if self.popup.isVisible():
                self.popup.set_status(message)
            else:
                QMessageBox.information(self.ball, "开机联动", message)
        except Exception as exc:
            QMessageBox.warning(
                self.ball,
                "开机联动设置失败",
                str(exc),
            )

    def quit(self) -> None:
        self.api_server.stop()
        self.app.quit()
