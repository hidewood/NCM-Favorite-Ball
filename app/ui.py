from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import hashlib
import io
import os
from pathlib import Path
from typing import Iterable

import qrcode
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QThreadPool, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QRegion
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFrame,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSlider,
    QSizePolicy,
    QStyle,
    QStyleOptionSlider,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .cloudmusic_control import (
    PlayerState,
    cdp_port_open,
    find_executable,
    is_cdp_ready,
    read_player_state,
    restart_with_cdp,
    seek_player,
    set_player_volume,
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


WALLPAPER_DIR = Path(r"C:\Users\HIDE\Pictures\Cat Wallpaper")
DEFAULT_WALLPAPER = WALLPAPER_DIR / "【哲风壁纸】交通锥-城市街道.png"
WALLPAPER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}

WM_NCHITTEST = 0x0084
HTCLIENT = 1
HTCAPTION = 2
HTLEFT = 10
HTRIGHT = 11
HTTOP = 12
HTTOPLEFT = 13
HTTOPRIGHT = 14
HTBOTTOM = 15
HTBOTTOMLEFT = 16
HTBOTTOMRIGHT = 17

RED = "#FF3B30"
ERROR = "#FF3B30"
TEXT = "#1D1D1F"
MUTED = "#6E6E73"
BORDER = "#E5E5EA"
SURFACE = "#F5F5F7"
SUCCESS = "#248A3D"
WARNING = "#C93400"
BACKGROUND = "#F7F7F8"
CONTROL = "#EAEAEC"
HOVER = "#E2E2E5"
THEME_MODE = "light"


def _apply_theme(mode: str = "light") -> str:
    """Resolve semantic colors for the selected persistent appearance."""
    global RED, ERROR, TEXT, MUTED, BORDER, SURFACE, SUCCESS, WARNING
    global BACKGROUND, CONTROL, HOVER, THEME_MODE

    mode = str(mode or "light").lower()
    mode = mode if mode in {"light", "dark", "lake"} else "light"
    THEME_MODE = mode
    if mode == "dark":
        RED = "#FF453A"
        ERROR = "#FF453A"
        TEXT = "#F5F5F7"
        MUTED = "#98989D"
        BORDER = "#3A3A3C"
        SURFACE = "#2C2C2E"
        SUCCESS = "#30D158"
        WARNING = "#FF9F0A"
        BACKGROUND = "#1C1C1E"
        CONTROL = "#323234"
        HOVER = "#3A3A3C"
    elif mode == "lake":
        RED = "#2F6FCA"
        ERROR = "#D93C38"
        TEXT = "#1F2D3D"
        MUTED = "#687A90"
        BORDER = "#C9D7E5"
        SURFACE = "#E4EDF4"
        SUCCESS = "#248A63"
        WARNING = "#B35B18"
        BACKGROUND = "#EDF3F7"
        CONTROL = "#DCE8F0"
        HOVER = "#CFDFEA"
    else:
        RED = "#FF3B30"
        ERROR = "#FF3B30"
        TEXT = "#1D1D1F"
        MUTED = "#6E6E73"
        BORDER = "#D8D8DC"
        SURFACE = "#F2F2F4"
        SUCCESS = "#248A3D"
        WARNING = "#C93400"
        BACKGROUND = "#F7F7F8"
        CONTROL = "#EAEAEC"
        HOVER = "#E2E2E5"
    return mode


def _cover_request_identity(track: Track) -> str:
    thumbnail = ""
    if track.cover_data:
        thumbnail = hashlib.sha1(track.cover_data).hexdigest()[:16]
    return "|".join(
        (
            str(track.netease_id or ""),
            track.title,
            track.artist,
            track.album,
            track.cover_url,
            thumbnail,
        )
    )


class FloatingBall(QWidget):
    clicked = Signal()
    login_requested = Signal()
    restart_requested = Signal()
    autostart_toggle_requested = Signal()
    precision_toggle_requested = Signal()
    quit_requested = Signal()
    position_changed = Signal(int, int)

    SIZE = 72

    def __init__(self) -> None:
        super().__init__()
        self._channel_ready = False
        self._autostart_enabled = False
        self._precision_enabled = True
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

    def set_precision_enabled(self, enabled: bool) -> None:
        self._precision_enabled = bool(enabled)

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

        precision_text = (
            "关闭：自动精确识别"
            if self._precision_enabled
            else "开启：自动精确识别"
        )
        precision = QAction(precision_text, menu)
        precision.triggered.connect(self.precision_toggle_requested.emit)
        menu.addAction(precision)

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


class ElidedLabel(QLabel):
    def __init__(self, text: str = "") -> None:
        super().__init__()
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setText(text)

    def setText(self, text: str) -> None:
        self._full_text = str(text or "")
        self.setToolTip(self._full_text)
        self._apply_elision()

    def full_text(self) -> str:
        return self._full_text

    def _apply_elision(self) -> None:
        available = max(0, self.width() - 2)
        visible = self._full_text
        if available > 0:
            visible = self.fontMetrics().elidedText(
                self._full_text,
                Qt.ElideRight,
                available,
            )
        QLabel.setText(self, visible)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_elision()


class SeekSlider(QSlider):
    clicked_value = Signal(int)

    def __init__(self) -> None:
        super().__init__(Qt.Horizontal)
        self.setMouseTracking(True)

    def _value_at(self, x: float) -> int:
        return QStyle.sliderValueFromPosition(
            self.minimum(),
            self.maximum(),
            max(0, min(self.width(), int(x))),
            max(1, self.width()),
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self.isEnabled():
            option = QStyleOptionSlider()
            self.initStyleOption(option)
            handle = self.style().subControlRect(
                QStyle.CC_Slider,
                option,
                QStyle.SC_SliderHandle,
                self,
            )
            if not handle.contains(event.position().toPoint()):
                value = self._value_at(event.position().x())
                self.setValue(value)
                self.clicked_value.emit(value)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if not (event.buttons() & Qt.LeftButton) and self.maximum() > 0:
            seconds = self._value_at(event.position().x())
            minutes, remainder = divmod(max(0, seconds), 60)
            self.setToolTip(f"跳转到 {minutes}:{remainder:02d}")
        super().mouseMoveEvent(event)


class VolumeButton(QPushButton):
    def __init__(self) -> None:
        super().__init__("")
        self._volume = 0
        self.setObjectName("volumeButton")
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip("静音")

    def set_volume(self, volume: int) -> None:
        self._volume = max(0, min(100, int(volume)))
        self.setToolTip("恢复音量" if self._volume == 0 else "静音")
        self.update()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = QColor("#F9FCFF") if self.isEnabled() else QColor(226, 234, 246, 168)
        painter.setPen(QPen(color, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(color)

        speaker = QPolygonF([
            QPointF(6, 12),
            QPointF(11, 12),
            QPointF(17, 8),
            QPointF(17, 22),
            QPointF(11, 18),
            QPointF(6, 18),
        ])
        painter.drawPolygon(speaker)
        if self._volume == 0:
            painter.drawLine(QPointF(20, 11), QPointF(26, 19))
            painter.drawLine(QPointF(26, 11), QPointF(20, 19))
        else:
            painter.setBrush(Qt.NoBrush)
            painter.drawArc(QRectF(15, 10, 9, 10), -55 * 16, 110 * 16)
            if self._volume >= 55:
                painter.drawArc(QRectF(13, 7, 16, 16), -48 * 16, 96 * 16)


class ToolbarIconButton(QPushButton):
    """Borderless toolbar control using a small native-looking vector glyph."""

    def __init__(self, action: str, tooltip: str) -> None:
        super().__init__("")
        self.action = action
        self.setObjectName("toolbarIcon")
        self.setFixedSize(30, 30)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(tooltip)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = QColor("#F8FBFF") if self.isEnabled() else QColor(225, 234, 246, 164)
        painter.setPen(QPen(color, 2.0, Qt.SolidLine, Qt.RoundCap))
        center = QPointF(self.width() / 2.0, self.height() / 2.0)

        if self.action == "add":
            painter.drawLine(
                QPointF(center.x() - 6, center.y()),
                QPointF(center.x() + 6, center.y()),
            )
            painter.drawLine(
                QPointF(center.x(), center.y() - 6),
                QPointF(center.x(), center.y() + 6),
            )
        elif self.action == "theme":
            swatches = (
                (QColor("#ECEDEF"), QPointF(center.x() - 5, center.y() - 3)),
                (QColor("#4E79B5"), QPointF(center.x() + 4, center.y() - 3)),
                (QColor("#43536C"), QPointF(center.x(), center.y() + 5)),
            )
            painter.setPen(QPen(color, 0.9))
            for swatch, point in swatches:
                painter.setBrush(swatch)
                painter.drawEllipse(point, 3.4, 3.4)
        elif self.action == "pin":
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(QPointF(center.x(), center.y() - 8), QPointF(center.x(), center.y() + 2))
            painter.drawLine(QPointF(center.x() - 5, center.y() - 4), QPointF(center.x() + 5, center.y() - 4))
            painter.drawLine(QPointF(center.x() - 4, center.y() + 2), QPointF(center.x() + 4, center.y() + 2))
            painter.drawLine(QPointF(center.x(), center.y() + 2), QPointF(center.x() - 3, center.y() + 8))
            painter.drawLine(QPointF(center.x(), center.y() + 2), QPointF(center.x() + 3, center.y() + 8))
        elif self.action == "close":
            painter.setBrush(Qt.NoBrush)
            painter.drawLine(
                QPointF(center.x() - 5.5, center.y() - 5.5),
                QPointF(center.x() + 5.5, center.y() + 5.5),
            )
            painter.drawLine(
                QPointF(center.x() + 5.5, center.y() - 5.5),
                QPointF(center.x() - 5.5, center.y() + 5.5),
            )
        else:
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            for offset in (-6, 0, 6):
                painter.drawEllipse(
                    QPointF(center.x() + offset, center.y()),
                    1.6,
                    1.6,
                )


def _theme_swatch_icon(color: str, selected: bool = False) -> QIcon:
    pixmap = QPixmap(24, 24)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing, True)
    if selected:
        painter.setPen(QPen(QColor("#2474FF"), 2.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawEllipse(QRectF(1.5, 1.5, 21, 21))
    painter.setPen(QPen(QColor("#FFFFFF"), 1.0))
    painter.setBrush(QColor(color))
    painter.drawEllipse(QRectF(4, 4, 16, 16))
    painter.end()
    return QIcon(pixmap)


class CoverLabel(QWidget):
    retry_requested = Signal()

    SIZE = 72
    RADIUS = 10

    def __init__(self) -> None:
        super().__init__()
        self._pixmap = QPixmap()
        self._state = "empty"
        self._spinner_angle = 0
        self._spinner_timer = QTimer(self)
        self._spinner_timer.setInterval(70)
        self._spinner_timer.timeout.connect(self._advance_spinner)
        self.setFixedSize(self.SIZE, self.SIZE)

    def clear_cover(self) -> None:
        self._pixmap = QPixmap()
        self._state = "empty"
        self._spinner_timer.stop()
        self.setCursor(Qt.ArrowCursor)
        self.update()

    def set_loading(self) -> None:
        self._pixmap = QPixmap()
        self._state = "loading"
        self.setToolTip("正在获取当前歌曲封面…")
        self.setCursor(Qt.ArrowCursor)
        self._spinner_timer.start()
        self.update()

    def set_unavailable(self, message: str, error: bool = False) -> None:
        self._pixmap = QPixmap()
        self._state = "error" if error else "unavailable"
        self._spinner_timer.stop()
        self.setToolTip(f"{message}\n点击重试")
        self.setCursor(Qt.PointingHandCursor)
        self.update()

    def _advance_spinner(self) -> None:
        self._spinner_angle = (self._spinner_angle + 28) % 360
        self.update()

    def set_cover_data(self, data: bytes) -> None:
        pixmap = QPixmap()
        if data and pixmap.loadFromData(data):
            self._pixmap = pixmap
            self._state = "image"
            self._spinner_timer.stop()
            self.setCursor(Qt.ArrowCursor)
        else:
            self._pixmap = QPixmap()
            self._state = "unavailable"
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setRenderHint(QPainter.SmoothPixmapTransform, True)

        widget_rect = QRectF(
            0,
            0,
            self.width(),
            self.height(),
        )

        clip = QPainterPath()
        clip.addRoundedRect(
            widget_rect,
            self.RADIUS,
            self.RADIUS,
        )
        painter.setClipPath(clip)

        # Visible only around a non-square original.
        painter.fillRect(widget_rect, QColor(SURFACE))

        if not self._pixmap.isNull():
            source_width = float(self._pixmap.width())
            source_height = float(self._pixmap.height())

            if source_width > 0 and source_height > 0:
                scale = min(
                    self.width() / source_width,
                    self.height() / source_height,
                )

                draw_width = source_width * scale
                draw_height = source_height * scale

                target = QRectF(
                    (self.width() - draw_width) / 2.0,
                    (self.height() - draw_height) / 2.0,
                    draw_width,
                    draw_height,
                )

                # Draw the entire native source exactly once. The painter
                # handles device-pixel scaling; no intermediate DPR resize.
                painter.drawPixmap(
                    target,
                    self._pixmap,
                    QRectF(
                        0,
                        0,
                        source_width,
                        source_height,
                    ),
                )
                return

        if self._state == "loading":
            painter.setPen(QPen(QColor("#C7C7CC"), 3.0))
            spinner = QRectF(23, 23, 26, 26)
            painter.drawArc(spinner, 0, 360 * 16)
            painter.setPen(QPen(QColor(RED), 3.0, Qt.SolidLine, Qt.RoundCap))
            painter.drawArc(
                spinner,
                self._spinner_angle * 16,
                92 * 16,
            )
            return

        painter.fillRect(
            widget_rect,
            QColor("#FFF2F1" if self._state == "error" else SURFACE),
        )
        painter.setPen(QColor(ERROR if self._state == "error" else MUTED))
        font = QFont("Segoe UI Symbol", 25)
        font.setBold(self._state == "error")
        painter.setFont(font)
        painter.drawText(
            widget_rect,
            Qt.AlignCenter,
            "!" if self._state == "error" else "♪",
        )

    def mouseReleaseEvent(self, event) -> None:
        if (
            event.button() == Qt.LeftButton
            and self._state in {"error", "unavailable"}
        ):
            self.retry_requested.emit()
        super().mouseReleaseEvent(event)


class MediaControlButton(QPushButton):
    """Small player button with hand-drawn vector icon (never an emoji)."""

    def __init__(self, action: str, tooltip: str) -> None:
        super().__init__("")
        self.action = action
        self._playing = False
        self.setObjectName("playControl" if action == "toggle" else "mediaControl")
        self.setToolTip(tooltip)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)

    def set_playing(self, playing: bool) -> None:
        playing = bool(playing)
        if playing != self._playing:
            self._playing = playing
            self.setToolTip("暂停" if playing else "播放")
            self.update()

    def paintEvent(self, event) -> None:
        # Let QSS draw the rounded button background/border first.
        super().paintEvent(event)

        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        color = QColor("#F8FBFF") if self.isEnabled() else QColor(225, 234, 246, 172)
        if self.action == "toggle":
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 255, 255, 30 if self.isEnabled() else 16))
            painter.drawEllipse(QRectF(self.width() / 2.0 - 20, self.height() / 2.0 - 20, 40, 40))

        painter.setPen(QPen(color, 2.8, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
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

        elif self._playing:
            painter.drawLine(QPointF(cx - 5, cy - 8), QPointF(cx - 5, cy + 8))
            painter.drawLine(QPointF(cx + 5, cy - 8), QPointF(cx + 5, cy + 8))

        else:
            play = QPolygonF([
                QPointF(cx - 6, cy - 9),
                QPointF(cx + 8, cy),
                QPointF(cx - 6, cy + 9),
            ])
            painter.drawPolygon(play)


class SidebarNavButton(QPushButton):
    """Sidebar navigation with vector icons so label fonts stay predictable."""

    def __init__(self, key: str, label: str) -> None:
        super().__init__("")
        self.key = key
        self.label = label
        self.setObjectName("navButton")
        self.setFixedHeight(48)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolTip(label)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)

        active = self.property("active") == "true"
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)

        icon_color = QColor("#FFFFFF") if active else QColor(242, 247, 255, 224)
        text_color = QColor("#FFFFFF") if active else QColor(242, 247, 255, 230)
        painter.setPen(QPen(icon_color, 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.setBrush(Qt.NoBrush)

        icon_rect = QRectF(16, 13, 20, 20)
        self._draw_icon(painter, icon_rect)

        font = QFont("Microsoft YaHei UI", 11)
        font.setWeight(QFont.DemiBold if active else QFont.Medium)
        painter.setFont(font)
        painter.setPen(text_color)
        painter.drawText(QRectF(50, 0, self.width() - 58, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.label)

    def _draw_icon(self, painter: QPainter, rect: QRectF) -> None:
        x = rect.x()
        y = rect.y()
        if self.key == "music":
            painter.drawLine(QPointF(x + 13, y + 3), QPointF(x + 13, y + 14))
            painter.drawLine(QPointF(x + 13, y + 3), QPointF(x + 18, y + 5))
            painter.setBrush(painter.pen().color())
            painter.drawEllipse(QRectF(x + 5, y + 12, 7, 6))
            painter.setBrush(Qt.NoBrush)
        elif self.key == "editor":
            painter.drawLine(QPointF(x + 5, y + 15), QPointF(x + 15, y + 5))
            painter.drawLine(QPointF(x + 13, y + 4), QPointF(x + 17, y + 8))
            painter.drawLine(QPointF(x + 4, y + 16), QPointF(x + 3, y + 19))
            painter.drawLine(QPointF(x + 3, y + 19), QPointF(x + 6, y + 18))
            painter.drawLine(QPointF(x + 4, y + 19), QPointF(x + 17, y + 19))
        else:
            points = [
                QPointF(x + 5, y + 5),
                QPointF(x + 15, y + 10),
                QPointF(x + 7, y + 17),
            ]
            painter.drawLine(points[0], points[1])
            painter.drawLine(points[1], points[2])
            painter.setBrush(painter.pen().color())
            for point in points:
                painter.drawEllipse(point, 3.2, 3.2)
            painter.setBrush(Qt.NoBrush)


class PlaylistButton(QPushButton):
    def __init__(self, playlist: Playlist, recent: bool = False) -> None:
        super().__init__()
        self.playlist = playlist
        self._recent = bool(recent)
        self._base_text = (
            ("最近  ·  " if recent else "")
            + playlist.name
            + (f"   ·   {playlist.track_count} 首" if playlist.track_count else "")
        )
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setObjectName("playlistRow")
        self.setProperty("rowState", "idle")
        self._display_text = self._base_text
        self.setText(self._display_text)
        self.setToolTip(self._base_text)

    def _apply_elision(self) -> None:
        available = max(60, self.width() - 28)
        self.setText(
            self.fontMetrics().elidedText(
                self._display_text,
                Qt.ElideRight,
                available,
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply_elision()

    def set_state(self, state: str) -> None:
        state = state if state in {"idle", "loading", "success", "error"} else "idle"
        self.setProperty("rowState", state)
        labels = {
            "idle": self._base_text,
            "loading": f"正在收藏  ·  {self.playlist.name}",
            "success": f"已收藏  ·  {self.playlist.name}",
            "error": f"收藏失败  ·  {self.playlist.name}",
        }
        self._display_text = labels[state]
        self._apply_elision()
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()


class PlaylistPopup(QFrame):
    # NetEase playlist IDs can exceed the signed 32-bit range used by
    # PySide's Signal(int). Keep the Python integer as an object instead.
    playlist_selected = Signal(object, str)
    playback_requested = Signal(str)
    volume_requested = Signal(int)
    seek_requested = Signal(int)
    cover_retry_requested = Signal()
    login_requested = Signal()
    refresh_requested = Signal()
    download_cover_requested = Signal()
    create_playlist_requested = Signal()
    theme_requested = Signal(str)
    wallpaper_changed = Signal(str)

    restart_requested = Signal()

    def __init__(
        self,
        theme_mode: str = "light",
        wallpaper_path: str = "",
    ) -> None:
        super().__init__()
        self.theme_mode = _apply_theme(theme_mode)
        dark = self.theme_mode == "dark"
        self.setWindowFlags(
            Qt.Popup
            | Qt.FramelessWindowHint
            | Qt.NoDropShadowWindowHint
        )
        self._applied_window_flags = self.windowFlags()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setObjectName("popupWindow")
        self.setMinimumWidth(720)
        self.setMaximumWidth(16777215)
        self.setMinimumHeight(500)
        self.setMaximumHeight(16777215)
        self.resize(920, 620)

        self._playlists: list[Playlist] = []
        self._recent_ids: list[int] = []
        self._saved_scroll_value = 0
        self._player_song_id = 0
        self._timeline_dragging = False
        self._updating_player_controls = False
        self._last_nonzero_volume = 50
        self._active_playlist_button: PlaylistButton | None = None
        self._music_popup_size: QSize | None = None
        self._workspace_popup_size: QSize | None = None
        self._current_tool_key = "music"
        self._wallpaper_path = self._resolve_wallpaper_path(wallpaper_path)
        self._background_pixmap = QPixmap(str(self._wallpaper_path))
        self._background_cache = QPixmap()
        self._background_cache_size = QSize()
        self._background_cache_device_ratio = 0.0
        self._wallpaper_scrim_alpha = self._calculate_wallpaper_scrim(self._background_pixmap)
        self._pinned = False
        self._drag_origin: QPoint | None = None
        self._resize_origin: QPoint | None = None
        self._resize_geometry = QRect()
        self._resize_edges: set[str] = set()
        self._resize_aspect_ratio = 1.0
        self._resize_filter_widget_ids: set[int] = set()
        self._edge_margin = 18
        self.setMouseTracking(True)

        loading_background = (
            "#48201E" if dark else
            "#DCE9F5" if self.theme_mode == "lake" else
            "#FFEDEC"
        )
        success_background = (
            "#183A22" if dark else
            "#DDEFE8" if self.theme_mode == "lake" else
            "#EAF6ED"
        )
        error_background = (
            "#48201E" if dark else
            "#E5EAF1" if self.theme_mode == "lake" else
            "#FFEDEC"
        )
        disabled = "#636366" if dark else "#AEAEB2"

        self.setStyleSheet(f"""
            QFrame#popup {{
                background: rgba(8, 12, 18, 146);
                border: 1px solid rgba(255, 255, 255, 72);
                border-radius: 18px;
                font-family: "Microsoft YaHei UI";
            }}
            QFrame#sidebar {{
                background: rgba(6, 9, 15, 218);
                border-right: 1px solid rgba(255, 255, 255, 78);
                border-top-left-radius: 18px;
                border-bottom-left-radius: 18px;
            }}
            QLabel#shellBrand {{
                color: rgba(255, 255, 255, 226);
                font-size: 14px;
                font-weight: 700;
            }}
            QPushButton#navButton {{
                background: transparent;
                color: rgba(246, 249, 255, 236);
                border: 1px solid rgba(255, 255, 255, 0);
                border-radius: 8px;
                padding: 0;
                font-family: "Microsoft YaHei UI";
            }}
            QPushButton#navButton:hover {{
                background: rgba(255, 255, 255, 62);
                color: white;
            }}
            QPushButton#navButton[active="true"] {{
                background: rgba(42, 119, 255, 226);
                border-color: rgba(132, 198, 255, 190);
                color: white;
            }}
            QWidget#contentColumn {{
                background: transparent;
            }}
            QFrame#playerSurface {{
                background: rgba(8, 12, 18, 152);
                border: 1px solid rgba(255, 255, 255, 62);
                border-radius: 10px;
            }}
            QLabel#appTitle {{
                color: rgba(235, 241, 248, 214);
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel#songTitle {{
                color: rgba(255, 255, 255, 235);
                font-family: "Microsoft YaHei UI";
                font-size: 19px;
                font-weight: 700;
            }}
            QLabel#artist {{
                color: rgba(232, 238, 247, 210);
                font-size: 12px;
            }}
            QLabel#section {{
                color: rgba(255, 255, 255, 232);
                font-family: "Microsoft YaHei UI";
                font-size: 17px;
                font-weight: 700;
            }}
            QFrame#separator {{
                background: rgba(255, 255, 255, 42);
                border: none;
                min-height: 1px;
                max-height: 1px;
            }}
            QLabel#status {{
                color: rgba(234, 240, 248, 210);
                font-size: 11px;
            }}
            QLabel#status[tone="success"] {{ color: {SUCCESS}; }}
            QLabel#status[tone="error"] {{ color: {ERROR}; }}
            QLabel#status[tone="warning"] {{ color: {WARNING}; }}
            QLineEdit {{
                background: rgba(4, 8, 13, 104);
                border: 1px solid rgba(255, 255, 255, 86);
                border-radius: 9px;
                padding: 8px 11px;
                color: rgba(255, 255, 255, 234);
                font-size: 12px;
            }}
            QLineEdit:focus {{
                border-color: rgba(94, 169, 255, 160);
                background: rgba(7, 13, 21, 126);
            }}
            QPushButton#playlistRow {{
                background: transparent;
                color: rgba(250, 252, 255, 236);
                border: none;
                border-bottom: 1px solid rgba(255, 255, 255, 56);
                border-radius: 0;
                min-height: 43px;
                padding: 0 8px;
                text-align: left;
                font-size: 13px;
            }}
            QPushButton#playlistRow:hover {{
                background: rgba(255, 255, 255, 44);
            }}
            QPushButton#playlistRow[rowState="loading"] {{
                background: {loading_background};
                color: {RED};
            }}
            QPushButton#playlistRow[rowState="success"] {{
                background: {success_background};
                color: {SUCCESS};
                font-weight: 600;
            }}
            QPushButton#playlistRow[rowState="error"] {{
                background: {error_background};
                color: {ERROR};
            }}
            QPushButton#primary {{
                background: {RED};
                color: white;
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
                font-weight: 600;
            }}
            QPushButton#primary:hover {{ background: {RED}; }}
            QPushButton#secondary {{
                background: rgba(7, 12, 19, 116);
                color: rgba(255, 255, 255, 238);
                border: 1px solid rgba(255, 255, 255, 84);
                border-radius: 8px;
                padding: 7px 10px;
            }}
            QPushButton#secondary:hover {{ background: rgba(255, 255, 255, 70); }}
            QPushButton#secondary:disabled {{
                color: rgba(190, 198, 210, 125);
                background: rgba(5, 9, 15, 70);
                border-color: rgba(255, 255, 255, 34);
            }}
            QPushButton#toolbarIcon,
            QPushButton#mediaControl,
            QPushButton#playControl,
            QPushButton#volumeButton {{
                background: transparent;
                border: none;
            }}
            QPushButton#toolbarIcon {{ border-radius: 15px; }}
            QPushButton#toolbarIcon:hover {{ background: rgba(255, 255, 255, 54); }}
            QPushButton#toolbarIcon:checked {{
                background: rgba(255, 255, 255, 66);
                border: 1px solid rgba(255, 255, 255, 90);
            }}
            QPushButton#mediaControl {{
                min-width: 42px;
                max-width: 42px;
                min-height: 42px;
                max-height: 42px;
                border-radius: 21px;
            }}
            QPushButton#playControl {{
                min-width: 48px;
                max-width: 48px;
                min-height: 44px;
                max-height: 44px;
                border-radius: 22px;
            }}
            QPushButton#mediaControl:hover,
            QPushButton#playControl:hover,
            QPushButton#volumeButton:hover {{ background: rgba(255, 255, 255, 52); }}
            QPushButton#mediaControl:pressed,
            QPushButton#playControl:pressed {{ background: rgba(255, 255, 255, 74); }}
            QPushButton#mediaControl:disabled,
            QPushButton#playControl:disabled {{ background: rgba(255, 255, 255, 14); }}
            QPushButton#volumeButton {{ border-radius: 15px; }}
            QLabel#controlTime, QLabel#controlLabel {{
                color: rgba(236, 242, 250, 210);
                font-size: 10px;
            }}
            QSlider::groove:horizontal {{
                height: 4px;
                background: rgba(255, 255, 255, 74);
                border-radius: 2px;
            }}
            QSlider::sub-page:horizontal {{
                background: rgba(142, 197, 255, 212);
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                width: 12px;
                height: 12px;
                margin: -4px 0;
                background: #F8FBFF;
                border: 1px solid rgba(7, 12, 19, 160);
                border-radius: 6px;
            }}
            QSlider::groove:horizontal:disabled {{
                background: rgba(255, 255, 255, 42);
            }}
            QSlider::sub-page:horizontal:disabled {{
                background: rgba(210, 224, 244, 96);
            }}
            QSlider::handle:horizontal:disabled {{
                background: rgba(235, 241, 250, 150);
                border: 1px solid rgba(7, 12, 19, 120);
            }}
            QScrollArea, QScrollArea > QWidget > QWidget {{
                background: transparent;
                border: none;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 0;
            }}
            QScrollBar::handle:vertical {{
                background: {MUTED};
                min-height: 28px;
                border-radius: 3px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        """)

        window_layout = QVBoxLayout(self)
        window_layout.setContentsMargins(0, 0, 0, 0)
        window_layout.setSpacing(0)
        self.surface = QFrame(self)
        self.surface.setObjectName("popup")
        self.surface.setAttribute(Qt.WA_TranslucentBackground, True)
        window_layout.addWidget(self.surface)

        shell = QVBoxLayout(self.surface)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.nav_buttons: dict[str, SidebarNavButton] = {}

        self.content_column = QWidget()
        self.content_column.setObjectName("contentColumn")
        outer = QVBoxLayout(self.content_column)
        outer.setContentsMargins(14, 12, 14, 10)
        outer.setSpacing(8)
        shell.addWidget(self.content_column, 1)

        top = QHBoxLayout()
        title = QLabel("网易云收藏")
        title.setObjectName("appTitle")
        title.setToolTip("按住顶部空白区域可拖动窗口")
        self.page_title = title
        top.addWidget(title)
        top.addStretch(1)
        self.background_button = QPushButton("背景")
        self.background_button.setObjectName("secondary")
        self.background_button.setToolTip("切换背景图")
        self.background_button.clicked.connect(self._show_wallpaper_menu)
        top.addWidget(self.background_button)
        self.pin_button = ToolbarIconButton("pin", "固定在最前")
        self.pin_button.setCheckable(True)
        self.pin_button.clicked.connect(self._toggle_pinned)
        top.addWidget(self.pin_button)
        self.theme_button = ToolbarIconButton("theme", "切换主题")
        self.theme_button.clicked.connect(self._show_theme_menu)
        top.addWidget(self.theme_button)
        self.more_button = ToolbarIconButton("more", "更多")
        self.more_button.clicked.connect(self._show_more_menu)
        top.addWidget(self.more_button)
        self.hide_button = ToolbarIconButton("close", "隐藏悬浮界面")
        self.hide_button.clicked.connect(self.hide)
        top.addWidget(self.hide_button)

        self.download_cover_action = QAction("下载原始封面", self)
        self.download_cover_action.triggered.connect(self._begin_cover_download)
        self.retry_cover_action = QAction("重新获取封面", self)
        self.retry_cover_action.triggered.connect(self.cover_retry_requested.emit)

        outer.addLayout(top)

        self.music_page = QWidget()
        self.music_page.setObjectName("musicPage")
        main_layout = QVBoxLayout(self.music_page)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(10)

        player_surface = QFrame()
        player_surface.setObjectName("playerSurface")
        song_layout = QVBoxLayout(player_surface)
        song_layout.setContentsMargins(14, 12, 14, 12)
        song_layout.setSpacing(8)

        summary_layout = QHBoxLayout()
        summary_layout.setSpacing(13)

        self.cover = CoverLabel()
        self.cover.retry_requested.connect(self.cover_retry_requested.emit)
        summary_layout.addWidget(self.cover)

        song_text = QVBoxLayout()
        song_text.setSpacing(3)
        self.song_title = ElidedLabel("正在读取当前歌曲…")
        self.song_title.setObjectName("songTitle")
        self.artist = ElidedLabel("")
        self.artist.setObjectName("artist")
        song_text.addStretch(1)
        song_text.addWidget(self.song_title)
        song_text.addWidget(self.artist)
        song_text.addStretch(1)
        summary_layout.addLayout(song_text, 1)

        song_layout.addLayout(summary_layout)

        progress_row = QHBoxLayout()
        progress_row.setSpacing(7)

        self.elapsed_label = QLabel("--:--")
        self.elapsed_label.setObjectName("controlTime")
        self.elapsed_label.setFixedWidth(34)
        progress_row.addWidget(self.elapsed_label)

        self.progress_slider = SeekSlider()
        self.progress_slider.setRange(0, 0)
        self.progress_slider.setSingleStep(1)
        self.progress_slider.setPageStep(10)
        self.progress_slider.setToolTip("播放进度")
        self.progress_slider.sliderPressed.connect(self._begin_progress_drag)
        self.progress_slider.sliderReleased.connect(self._finish_progress_drag)
        self.progress_slider.valueChanged.connect(self._preview_progress)
        self.progress_slider.clicked_value.connect(self._seek_from_click)
        progress_row.addWidget(self.progress_slider, 1)

        self.duration_label = QLabel("--:--")
        self.duration_label.setObjectName("controlTime")
        self.duration_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.duration_label.setFixedWidth(34)
        progress_row.addWidget(self.duration_label)
        song_layout.addLayout(progress_row)

        transport_row = QHBoxLayout()
        transport_row.setSpacing(2)

        volume_width = 150
        volume_container = QWidget()
        volume_container.setFixedWidth(volume_width)
        volume_group = QHBoxLayout(volume_container)
        volume_group.setContentsMargins(0, 0, 0, 0)
        volume_group.setSpacing(3)
        self.volume_button = VolumeButton()
        self.volume_button.clicked.connect(self._toggle_mute)
        volume_group.addWidget(self.volume_button)

        self.volume_slider = QSlider(Qt.Horizontal)
        self.volume_slider.setRange(0, 100)
        self.volume_slider.setSingleStep(1)
        self.volume_slider.setPageStep(5)
        self.volume_slider.setFixedWidth(68)
        self.volume_slider.setToolTip("网易云音量")
        self.volume_slider.valueChanged.connect(self._request_volume)
        volume_group.addWidget(self.volume_slider)
        self.volume_percent = QLabel("--%")
        self.volume_percent.setObjectName("controlTime")
        self.volume_percent.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.volume_percent.setFixedWidth(38)
        self.volume_percent.setToolTip("当前网易云音量")
        volume_group.addWidget(self.volume_percent)
        transport_row.addWidget(volume_container)
        transport_row.addStretch(1)

        controls = QHBoxLayout()
        controls.setSpacing(3)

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
        transport_row.addLayout(controls)
        transport_row.addStretch(1)
        balance_spacer = QWidget()
        balance_spacer.setFixedWidth(volume_width)
        balance_spacer.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        transport_row.addWidget(balance_spacer)

        song_layout.addLayout(transport_row)
        self.set_player_controls_available(False)

        main_layout.addWidget(player_surface)

        separator = QFrame()
        separator.setObjectName("separator")
        main_layout.addWidget(separator)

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
        main_layout.addWidget(self.repair_frame)

        section_row = QHBoxLayout()
        section = QLabel("收藏到歌单")
        section.setObjectName("section")
        section_row.addWidget(section)
        section_row.addStretch(1)
        self.login_button = QPushButton("扫码登录")
        self.login_button.setObjectName("primary")
        self.login_button.clicked.connect(self.login_requested.emit)
        self.login_button.hide()
        section_row.addWidget(self.login_button)
        self.create_playlist_button = ToolbarIconButton("add", "新建歌单")
        self.create_playlist_button.clicked.connect(
            self.create_playlist_requested.emit
        )
        self.create_playlist_button.hide()
        section_row.addWidget(self.create_playlist_button)
        main_layout.addLayout(section_row)

        self.search = QLineEdit()
        self.search.setPlaceholderText("搜索歌单")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._rebuild_rows)
        main_layout.addWidget(self.search)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        # Keep the footer visible when the popup is constrained by a small
        # screen. The scroll area should absorb the height reduction.
        self.scroll.setMinimumHeight(140)
        self.scroll.setMaximumHeight(1000)

        self.rows_host = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_host)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(0)
        self.rows_layout.addStretch(1)
        self.scroll.setWidget(self.rows_host)
        main_layout.addWidget(self.scroll, 1)

        self.status = QLabel("")
        self.status.setObjectName("status")
        self.status.setProperty("tone", "neutral")
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(15)
        main_layout.addWidget(self.status)

        outer.addWidget(self.music_page, 1)
        self._install_edge_resize_filters()
        self._update_nav_state()

        self._row_buttons: list[PlaylistButton] = []

    def _menu_style(self) -> str:
        return f"""
            QMenu {{
                background: rgba(12, 16, 24, 232);
                color: rgba(250, 252, 255, 238);
                border: 1px solid rgba(255, 255, 255, 86);
                border-radius: 9px;
                padding: 5px;
                font-family: "Microsoft YaHei UI";
                font-size: 12px;
            }}
            QMenu::item {{
                border-radius: 6px;
                padding: 7px 28px 7px 8px;
            }}
            QMenu::item:selected {{ background: rgba(48, 124, 246, 156); }}
            QMenu::item:disabled {{ color: rgba(180, 188, 200, 150); }}
        """

    def _invalidate_background_cache(self) -> None:
        self._background_cache = QPixmap()
        self._background_cache_size = QSize()
        self._background_cache_device_ratio = 0.0

    def _background_for_current_size(self) -> QPixmap:
        if self._background_pixmap.isNull():
            return QPixmap()
        dpr = max(1.0, self.devicePixelRatioF())
        cache_size = QSize(
            max(1, round(self.width() * dpr)),
            max(1, round(self.height() * dpr)),
        )
        if (
            not self._background_cache.isNull()
            and self._background_cache_size == cache_size
            and abs(self._background_cache_device_ratio - dpr) < 0.01
        ):
            return self._background_cache

        pixmap = self._background_pixmap
        image_width = pixmap.width()
        image_height = pixmap.height()
        target_ratio = max(1, self.width()) / max(1, self.height())
        image_ratio = image_width / max(1, image_height)
        if target_ratio > image_ratio:
            source_width = image_width
            source_height = max(1, round(image_width / target_ratio))
            source_x = 0
            source_y = max(0, round((image_height - source_height) / 2))
        else:
            source_height = image_height
            source_width = max(1, round(image_height * target_ratio))
            source_x = max(0, round((image_width - source_width) / 2))
            source_y = 0

        cached = pixmap.copy(QRect(source_x, source_y, source_width, source_height)).scaled(
            cache_size,
            Qt.IgnoreAspectRatio,
            Qt.SmoothTransformation,
        )
        cached.setDevicePixelRatio(dpr)
        self._background_cache = cached
        self._background_cache_size = cache_size
        self._background_cache_device_ratio = dpr
        return self._background_cache

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        painter.setClipPath(path)

        if not self._background_pixmap.isNull():
            painter.drawPixmap(self.rect(), self._background_for_current_size())
        else:
            painter.fillRect(self.rect(), QColor(18, 22, 30))

        painter.fillRect(self.rect(), QColor(3, 6, 11, self._wallpaper_scrim_alpha))
        painter.setClipping(False)
        painter.setPen(QPen(QColor(255, 255, 255, 78), 1.0))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), 18, 18)
        super().paintEvent(event)

    def _show_theme_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        options = (
            ("light", "浅色", "#ECEDEF"),
            ("dark", "深色", "#43536C"),
            ("lake", "湖光", "#4E79B5"),
        )
        for mode, label, color in options:
            selected = mode == self.theme_mode
            action = QAction(_theme_swatch_icon(color, selected), label, menu)
            action.setCheckable(True)
            action.setChecked(selected)
            action.triggered.connect(
                lambda checked=False, selected_mode=mode:
                self.theme_requested.emit(selected_mode)
            )
            menu.addAction(action)
        anchor = self.theme_button.mapToGlobal(
            QPoint(self.theme_button.width(), self.theme_button.height())
        )
        menu.exec(QPoint(anchor.x() - menu.sizeHint().width(), anchor.y()))

    def _show_wallpaper_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        for path in self._wallpaper_candidates():
            action = QAction(path.stem, menu)
            action.setCheckable(True)
            action.setChecked(path == self._wallpaper_path)
            action.triggered.connect(
                lambda checked=False, selected=path:
                self.set_wallpaper_path(str(selected))
            )
            menu.addAction(action)
        if menu.actions():
            menu.addSeparator()
        choose_action = QAction("选择其他图片…", menu)
        choose_action.triggered.connect(self._choose_wallpaper_file)
        menu.addAction(choose_action)
        anchor = self.background_button.mapToGlobal(
            QPoint(self.background_button.width(), self.background_button.height())
        )
        menu.exec(QPoint(anchor.x() - menu.sizeHint().width(), anchor.y()))

    def _choose_wallpaper_file(self) -> None:
        path_text, _ = QFileDialog.getOpenFileName(
            self,
            "选择背景图",
            str(WALLPAPER_DIR if WALLPAPER_DIR.exists() else Path.home()),
            "Images (*.png *.jpg *.jpeg *.webp *.bmp)",
        )
        if path_text:
            self.set_wallpaper_path(path_text)

    def _wallpaper_candidates(self) -> list[Path]:
        if not WALLPAPER_DIR.exists():
            return []
        return sorted(
            (
                path.resolve()
                for path in WALLPAPER_DIR.iterdir()
                if path.is_file() and path.suffix.lower() in WALLPAPER_EXTENSIONS
            ),
            key=lambda path: path.name.casefold(),
        )

    def _resolve_wallpaper_path(self, path: str) -> Path:
        candidate = Path(path) if path else DEFAULT_WALLPAPER
        if candidate.exists() and candidate.suffix.lower() in WALLPAPER_EXTENSIONS:
            return candidate.resolve()
        if DEFAULT_WALLPAPER.exists():
            return DEFAULT_WALLPAPER.resolve()
        candidates = self._wallpaper_candidates()
        return candidates[0] if candidates else candidate

    def set_wallpaper_path(self, path: str) -> None:
        selected = self._resolve_wallpaper_path(path)
        self._wallpaper_path = selected
        self._background_pixmap = QPixmap(str(selected))
        self._invalidate_background_cache()
        self._wallpaper_scrim_alpha = self._calculate_wallpaper_scrim(self._background_pixmap)
        self.wallpaper_changed.emit(str(selected))
        self.update()

    def _calculate_wallpaper_scrim(self, pixmap: QPixmap) -> int:
        if pixmap.isNull():
            return 142
        sample = pixmap.scaled(72, 40, Qt.KeepAspectRatio, Qt.FastTransformation).toImage()
        if sample.isNull():
            return 142
        count = 0
        brightness_total = 0.0
        edge_total = 0.0
        last = None
        step_x = max(1, sample.width() // 36)
        step_y = max(1, sample.height() // 20)
        for y in range(0, sample.height(), step_y):
            for x in range(0, sample.width(), step_x):
                color = sample.pixelColor(x, y)
                brightness = (
                    color.red() * 0.299
                    + color.green() * 0.587
                    + color.blue() * 0.114
                )
                brightness_total += brightness
                if last is not None:
                    edge_total += abs(brightness - last)
                last = brightness
                count += 1
        if count <= 0:
            return 142
        brightness = brightness_total / count
        edge = edge_total / max(1, count - 1)
        alpha = 118 + int(max(0, brightness - 70) * 0.18) + int(edge * 0.45)
        return max(118, min(176, alpha))

    def _show_tool_page(self, key: str) -> None:
        key = "music"
        if key == self._current_tool_key:
            return
        self._current_tool_key = key
        self.page_title.setText("网易云收藏")
        self._update_nav_state()
        self._apply_window_mode(editor_mode=True)
        self._resize_for_workspace()

    def _update_nav_state(self) -> None:
        for key, button in self.nav_buttons.items():
            button.setProperty("active", "true" if key == self._current_tool_key else "false")
            button.style().unpolish(button)
            button.style().polish(button)

    def _toggle_pinned(self) -> None:
        self._pinned = self.pin_button.isChecked()
        self.pin_button.setToolTip("取消固定在最前" if self._pinned else "固定在最前")
        self._apply_window_mode(editor_mode=True)

    def _apply_window_mode(self, editor_mode: bool) -> None:
        visible = self.isVisible()
        flags = Qt.FramelessWindowHint | Qt.NoDropShadowWindowHint
        if editor_mode or self._pinned:
            flags |= Qt.Tool
        else:
            flags |= Qt.Popup
        if self._pinned:
            flags |= Qt.WindowStaysOnTopHint
        if self._applied_window_flags == flags:
            if visible and self._pinned:
                self.raise_()
                self.activateWindow()
            return
        if visible:
            self.hide()
        self.setWindowFlags(flags)
        self._applied_window_flags = flags
        if visible:
            self.show()
            self.raise_()
            if self._pinned:
                self.activateWindow()

    def _resize_for_workspace(self) -> None:
        self.setMinimumWidth(720)
        self.setMaximumWidth(16777215)
        self.setMinimumHeight(500)
        self.setMaximumHeight(16777215)

        screen = self.screen() or QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        if self._workspace_popup_size is not None:
            target_width = max(720, self._workspace_popup_size.width())
            target_height = max(500, self._workspace_popup_size.height())
            if available is not None:
                target_width = min(target_width, max(720, available.width() - 24))
                target_height = min(target_height, max(500, available.height() - 24))
        else:
            target_width = 920
            target_height = 620
            if available is not None:
                max_width = max(720, available.width() - 24)
                max_height = max(500, available.height() - 24)
                scale = min(1.0, max_width / target_width, max_height / target_height)
                target_width = max(720, round(target_width * scale))
                target_height = max(500, round(target_height * scale))

        target_size = QSize(target_width, target_height)
        if self.size() != target_size:
            self.resize(target_size)
        self._workspace_popup_size = self.size()
        if available is not None:
            x = min(max(self.x(), available.left() + 12), available.right() - self.width() + 1)
            y = min(max(self.y(), available.top() + 12), available.bottom() - self.height() + 1)
            self.move(x, y)

    def is_editor_page_active(self) -> bool:
        return True

    def prepare_for_open(self) -> None:
        self._apply_window_mode(editor_mode=True)
        self._resize_for_workspace()

    def _restore_music_page_size(self) -> None:
        self._resize_for_workspace()

    def _install_edge_resize_filters(self) -> None:
        def add_viewport(widget: QWidget) -> list[QWidget]:
            viewport = widget.viewport() if hasattr(widget, "viewport") else None
            return [viewport] if isinstance(viewport, QWidget) else []

        widgets = [
            self,
            self.surface,
            self.content_column,
            self.music_page,
            self.search,
            self.scroll,
            self.scroll.viewport(),
            self.rows_host,
        ]
        widgets.extend(add_viewport(self.scroll))
        widgets.extend(self.findChildren(QWidget))
        for widget in widgets:
            self._watch_resize_widget(widget)

    def _watch_resize_widget(self, widget: QWidget) -> None:
        widget_id = id(widget)
        if widget_id in self._resize_filter_widget_ids:
            return
        self._resize_filter_widget_ids.add(widget_id)
        try:
            widget.setMouseTracking(True)
            widget.installEventFilter(self)
        except RuntimeError:
            pass

    def _resize_edges_at(self, pos: QPoint) -> set[str]:
        edges: set[str] = set()
        margin = self._edge_margin
        if pos.x() <= margin:
            edges.add("left")
        elif pos.x() >= self.width() - margin:
            edges.add("right")
        if pos.y() <= margin:
            edges.add("top")
        elif pos.y() >= self.height() - margin:
            edges.add("bottom")
        return edges

    def _cursor_for_edges(self, edges: set[str]) -> Qt.CursorShape:
        if {"left", "top"} <= edges or {"right", "bottom"} <= edges:
            return Qt.SizeFDiagCursor
        if {"right", "top"} <= edges or {"left", "bottom"} <= edges:
            return Qt.SizeBDiagCursor
        if "left" in edges or "right" in edges:
            return Qt.SizeHorCursor
        if "top" in edges or "bottom" in edges:
            return Qt.SizeVerCursor
        return Qt.ArrowCursor

    def _hit_test_code_for_edges(self, edges: set[str]) -> int:
        if {"left", "top"} <= edges:
            return HTTOPLEFT
        if {"right", "top"} <= edges:
            return HTTOPRIGHT
        if {"left", "bottom"} <= edges:
            return HTBOTTOMLEFT
        if {"right", "bottom"} <= edges:
            return HTBOTTOMRIGHT
        if "left" in edges:
            return HTLEFT
        if "right" in edges:
            return HTRIGHT
        if "top" in edges:
            return HTTOP
        if "bottom" in edges:
            return HTBOTTOM
        return HTCLIENT

    def _qt_edges_for_resize(self, edges: set[str]) -> Qt.Edges:
        qt_edges = Qt.Edges()
        if "left" in edges:
            qt_edges |= Qt.LeftEdge
        if "right" in edges:
            qt_edges |= Qt.RightEdge
        if "top" in edges:
            qt_edges |= Qt.TopEdge
        if "bottom" in edges:
            qt_edges |= Qt.BottomEdge
        return qt_edges

    def _start_system_resize(self, edges: set[str]) -> bool:
        handle = self.windowHandle()
        if handle is None:
            return False
        qt_edges = self._qt_edges_for_resize(edges)
        if not qt_edges:
            return False
        try:
            return bool(handle.startSystemResize(qt_edges))
        except Exception:
            return False

    def _can_drag_from(self, pos: QPoint) -> bool:
        if pos.y() > 46:
            return False
        child = self.childAt(pos)
        blocked = (QPushButton, QComboBox, QLineEdit, QSlider, QTextEdit, QScrollArea)
        return child is None or not isinstance(child, blocked)

    def _edge_pos_from_event(self, watched: object, event) -> QPoint | None:
        if not isinstance(watched, QWidget):
            return None
        if hasattr(event, "globalPosition"):
            return self.mapFromGlobal(event.globalPosition().toPoint())
        if hasattr(event, "position"):
            return self.mapFromGlobal(watched.mapToGlobal(event.position().toPoint()))
        return None

    def _begin_edge_resize(self, global_pos: QPoint, edges: set[str]) -> None:
        self._resize_edges = set(edges)
        self._resize_origin = QPoint(global_pos)
        self._resize_geometry = self.geometry()
        self._resize_aspect_ratio = max(
            0.1,
            self._resize_geometry.width() / max(1, self._resize_geometry.height()),
        )
        self.grabMouse(self._cursor_for_edges(edges))

    def _resize_from_global_pos(self, global_pos: QPoint) -> None:
        if self._resize_origin is None or not self._resize_edges:
            return
        delta = global_pos - self._resize_origin
        rect = QRect(self._resize_geometry)
        min_width = self.minimumWidth()
        min_height = self.minimumHeight()

        corner_resize = (
            ("left" in self._resize_edges or "right" in self._resize_edges)
            and ("top" in self._resize_edges or "bottom" in self._resize_edges)
        )
        if corner_resize:
            if "left" in self._resize_edges:
                candidate_width = max(min_width, self._resize_geometry.width() - delta.x())
            else:
                candidate_width = max(min_width, self._resize_geometry.width() + delta.x())
            if "top" in self._resize_edges:
                candidate_height = max(min_height, self._resize_geometry.height() - delta.y())
            else:
                candidate_height = max(min_height, self._resize_geometry.height() + delta.y())

            width_from_height = round(candidate_height * self._resize_aspect_ratio)
            height_from_width = round(candidate_width / self._resize_aspect_ratio)
            if abs(candidate_width - self._resize_geometry.width()) >= abs(candidate_height - self._resize_geometry.height()):
                new_width = candidate_width
                new_height = max(min_height, height_from_width)
            else:
                new_width = max(min_width, width_from_height)
                new_height = candidate_height

            if "left" in self._resize_edges:
                rect.setLeft(rect.right() - new_width + 1)
            else:
                rect.setRight(rect.left() + new_width - 1)
            if "top" in self._resize_edges:
                rect.setTop(rect.bottom() - new_height + 1)
            else:
                rect.setBottom(rect.top() + new_height - 1)
        else:
            if "left" in self._resize_edges:
                rect.setLeft(min(rect.left() + delta.x(), rect.right() - min_width))
            if "right" in self._resize_edges:
                rect.setRight(max(rect.right() + delta.x(), rect.left() + min_width))
            if "top" in self._resize_edges:
                rect.setTop(min(rect.top() + delta.y(), rect.bottom() - min_height))
            if "bottom" in self._resize_edges:
                rect.setBottom(max(rect.bottom() + delta.y(), rect.top() + min_height))

        self.setGeometry(rect)

    def _finish_edge_resize(self) -> None:
        if self.is_editor_page_active():
            self._workspace_popup_size = self.size()
        self._resize_origin = None
        self._resize_edges.clear()
        self.releaseMouse()
        self.setCursor(Qt.ArrowCursor)

    def eventFilter(self, watched: object, event) -> bool:
        if not self.is_editor_page_active():
            return super().eventFilter(watched, event)

        event_type = event.type()
        if event_type in (QEvent.MouseMove, QEvent.MouseButtonPress):
            pos = self._edge_pos_from_event(watched, event)
            if pos is None:
                return super().eventFilter(watched, event)
            edges = self._resize_edges_at(pos)
            if event_type == QEvent.MouseMove:
                if self._resize_origin is not None and self._resize_edges:
                    global_pos = event.globalPosition().toPoint()
                    self._resize_from_global_pos(global_pos)
                    return True
                if edges:
                    self.setCursor(self._cursor_for_edges(edges))
                    return False
            elif (
                event_type == QEvent.MouseButtonPress
                and event.button() == Qt.LeftButton
                and edges
            ):
                if len(edges) < 2 and self._start_system_resize(edges):
                    return True
                self._begin_edge_resize(event.globalPosition().toPoint(), edges)
                return True
        elif event_type == QEvent.MouseButtonRelease:
            if self._resize_origin is not None:
                self._finish_edge_resize()
                return True
        elif event_type == QEvent.Leave:
            if self._resize_origin is None:
                self.setCursor(Qt.ArrowCursor)

        return super().eventFilter(watched, event)

    def nativeEvent(self, event_type, message):
        if event_type not in ("windows_generic_MSG", "windows_dispatcher_MSG"):
            return False, 0
        try:
            msg = ctypes.wintypes.MSG.from_address(int(message))
        except Exception:
            return False, 0
        if msg.message != WM_NCHITTEST:
            return False, 0

        x = ctypes.c_short(msg.lParam & 0xFFFF).value
        y = ctypes.c_short((msg.lParam >> 16) & 0xFFFF).value
        pos = self.mapFromGlobal(QPoint(x, y))
        if not self.rect().contains(pos):
            return False, 0

        edges = self._resize_edges_at(pos)
        if edges:
            return True, self._hit_test_code_for_edges(edges)
        if self._can_drag_from(pos):
            return True, HTCAPTION
        return False, 0

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            pos = event.position().toPoint()
            edges = self._resize_edges_at(pos)
            if edges:
                if len(edges) < 2 and self._start_system_resize(edges):
                    event.accept()
                    return
                self._begin_edge_resize(event.globalPosition().toPoint(), edges)
                event.accept()
                return
            if self._can_drag_from(pos):
                self._drag_origin = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        global_pos = event.globalPosition().toPoint()
        if self._resize_origin is not None and self._resize_edges:
            self._resize_from_global_pos(global_pos)
            event.accept()
            return

        if self._drag_origin is not None:
            self.move(global_pos - self._drag_origin)
            event.accept()
            return

        edges = self._resize_edges_at(event.position().toPoint())
        self.setCursor(self._cursor_for_edges(edges))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_origin is not None:
            self._finish_edge_resize()
            event.accept()
            return
        if self.is_editor_page_active():
            self._workspace_popup_size = self.size()
        self._drag_origin = None
        self._resize_origin = None
        self._resize_edges.clear()
        self.setCursor(Qt.ArrowCursor)
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event) -> None:
        if self._drag_origin is None and self._resize_origin is None:
            self.setCursor(Qt.ArrowCursor)
        super().leaveEvent(event)

    def _show_more_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(self._menu_style())
        menu.addAction(self.retry_cover_action)
        menu.addAction(self.download_cover_action)
        anchor = self.more_button.mapToGlobal(
            QPoint(self.more_button.width(), self.more_button.height())
        )
        menu.exec(QPoint(anchor.x() - menu.sizeHint().width(), anchor.y()))

    def _begin_cover_download(self) -> None:
        self.download_cover_action.setEnabled(False)
        self.more_button.setEnabled(False)
        self.set_status('正在获取原始封面…', "neutral")
        self.download_cover_requested.emit()

    def _on_cover_download_saved(self, result: dict) -> None:
        relative_path = ''
        if isinstance(result, dict):
            relative_path = str(result.get('relative_path') or '')
        if relative_path:
            self.set_status(f'原始封面已保存 ✓  {relative_path}', "success")
        else:
            self.set_status('原始封面已保存 ✓', "success")

    def _on_cover_download_error(self, message: str) -> None:
        self.set_status(str(message or '原始封面下载失败。'), "error")

    def _finish_cover_download(self) -> None:
        self.download_cover_action.setEnabled(True)
        self.more_button.setEnabled(True)

    def reset_for_open(self) -> None:
        self.prepare_for_open()
        if self._current_tool_key != "music":
            return
        self.cover.set_loading()
        self.song_title.setText("正在读取当前歌曲…")
        self.artist.setText("")
        self.set_status("正在准备…")
        self.repair_frame.hide()
        self.login_button.hide()
        self.set_playback_busy(False)
        self.set_player_controls_available(False)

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

    @staticmethod
    def _format_time(seconds: int | float) -> str:
        total = max(0, int(seconds or 0))
        minutes, remainder = divmod(total, 60)
        return f"{minutes}:{remainder:02d}"

    def set_player_controls_available(self, available: bool) -> None:
        available = bool(available)
        self.progress_slider.setEnabled(available)
        self.volume_slider.setEnabled(available)
        self.volume_button.setEnabled(available)
        if not available:
            self._player_song_id = 0
            self._timeline_dragging = False
            self._updating_player_controls = True
            try:
                self.progress_slider.setRange(0, 0)
                self.progress_slider.setValue(0)
                self.elapsed_label.setText("--:--")
                self.duration_label.setText("--:--")
                self.volume_percent.setText("--%")
                self.volume_button.set_volume(0)
                self.toggle_button.set_playing(False)
            finally:
                self._updating_player_controls = False

    def set_player_state(self, state: PlayerState) -> None:
        if not isinstance(state, PlayerState):
            return

        self._player_song_id = int(state.song_id or 0)
        duration = max(0, int(round(state.duration_seconds)))
        position = max(0, min(duration, int(round(state.position_seconds))))
        available = self._player_song_id > 0 and duration > 0
        self.progress_slider.setEnabled(available)
        self.volume_slider.setEnabled(self._player_song_id > 0)
        self.volume_button.setEnabled(self._player_song_id > 0)
        self.toggle_button.set_playing(state.is_playing)

        self._updating_player_controls = True
        try:
            if not self._timeline_dragging:
                self.progress_slider.setRange(0, duration)
                self.progress_slider.setValue(position)
                self.elapsed_label.setText(self._format_time(position))
            self.duration_label.setText(
                self._format_time(duration) if duration else "--:--"
            )
            if not self.volume_slider.isSliderDown():
                self.volume_slider.setValue(state.volume_percent)
                self.volume_slider.setToolTip(
                    f"网易云音量：{state.volume_percent}%"
                )
            self.volume_percent.setText(f"{state.volume_percent}%")
            self.volume_button.set_volume(state.volume_percent)
            if state.volume_percent > 0:
                self._last_nonzero_volume = state.volume_percent
        finally:
            self._updating_player_controls = False

    def _begin_progress_drag(self) -> None:
        self._timeline_dragging = True

    def _preview_progress(self, value: int) -> None:
        if self._timeline_dragging:
            self.elapsed_label.setText(self._format_time(value))

    def _finish_progress_drag(self) -> None:
        if not self._timeline_dragging:
            return
        self._timeline_dragging = False
        if self._player_song_id > 0 and self.progress_slider.maximum() > 0:
            self.seek_requested.emit(self.progress_slider.value())

    def _seek_from_click(self, value: int) -> None:
        if self._player_song_id <= 0 or self.progress_slider.maximum() <= 0:
            return
        self.elapsed_label.setText(self._format_time(value))
        self.seek_requested.emit(value)

    def _toggle_mute(self) -> None:
        if self._player_song_id <= 0:
            return
        current = self.volume_slider.value()
        target = self._last_nonzero_volume if current == 0 else 0
        self.volume_slider.setValue(target)

    def _request_volume(self, value: int) -> None:
        if self._updating_player_controls or self._player_song_id <= 0:
            return
        self.volume_slider.setToolTip(f"网易云音量：{value}%")
        self.volume_percent.setText(f"{value}%")
        self.volume_button.set_volume(value)
        if value > 0:
            self._last_nonzero_volume = value
        self.volume_requested.emit(value)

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
        self.create_playlist_button.hide()
        self.set_status(message, "warning")

    def set_status(self, text: str, tone: str = "neutral") -> None:
        tone = tone if tone in {"neutral", "success", "error", "warning"} else "neutral"
        self.status.setProperty("tone", tone)
        self.status.setText(text)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def set_playlists(self, playlists: list[Playlist], recent_ids: list[int]) -> None:
        self._playlists = list(playlists)
        self._recent_ids = list(recent_ids)
        self.login_button.hide()
        self.create_playlist_button.show()
        self.set_status(
            "" if playlists else "没有找到可写入的自建歌单。"
        )
        self._rebuild_rows()

    def _clear_rows(self) -> None:
        self._active_playlist_button = None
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
            self._watch_resize_widget(button)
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

        for button in self._row_buttons:
            button.set_state("loading" if button.playlist.id == playlist.id else "idle")
            if button.playlist.id == playlist.id:
                self._active_playlist_button = button

        # Give immediate visual feedback before any network work starts.
        self.set_status(f"准备收藏到「{playlist.name}」…")
        self.playlist_selected.emit(playlist.id, playlist.name)

    def set_playlist_result(self, success: bool) -> None:
        if self._active_playlist_button is not None:
            self._active_playlist_button.set_state("success" if success else "error")

    def set_busy(self, busy: bool) -> None:
        self.login_button.setDisabled(busy)
        self.create_playlist_button.setDisabled(busy)
        self.repair_button.setDisabled(busy)
        self.background_button.setDisabled(busy)
        self.theme_button.setDisabled(busy)
        self.more_button.setDisabled(busy)
        for button in self.nav_buttons.values():
            button.setDisabled(busy)
        for button in self._row_buttons:
            button.setDisabled(busy)

        QTimer.singleShot(0, self._restore_scroll_position)
        QTimer.singleShot(60, self._restore_scroll_position)


class CreatePlaylistDialog(QDialog):
    submitted = Signal(str, str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        _apply_theme(THEME_MODE)
        self.cover_path = ""
        self.setWindowTitle("新建歌单")
        self.setModal(True)
        self.setMinimumWidth(460)
        self.resize(500, 470)
        self.setStyleSheet(f"""
            QDialog {{
                background: {BACKGROUND};
                font-family: "Microsoft YaHei UI";
            }}
            QLabel {{ color: {TEXT}; }}
            QLabel#muted {{ color: {MUTED}; font-size: 11px; }}
            QLabel#coverPreview {{
                background: {SURFACE};
                border: 1px solid {BORDER};
                border-radius: 10px;
                color: {MUTED};
            }}
            QLineEdit, QTextEdit {{
                background: {SURFACE};
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 9px 11px;
                color: {TEXT};
            }}
            QLineEdit:focus, QTextEdit:focus {{
                background: {CONTROL};
                border: 1px solid {MUTED};
            }}
            QPushButton {{
                border: none;
                border-radius: 8px;
                padding: 8px 12px;
                background: {SURFACE};
                color: {TEXT};
            }}
            QPushButton#primary {{
                background: {RED};
                color: #FFFFFF;
                font-weight: 700;
            }}
        """)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(22, 20, 22, 18)
        outer.setSpacing(14)

        form = QFormLayout()
        form.setSpacing(10)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)

        self.name_edit = QLineEdit()
        self.name_edit.setMaxLength(40)
        self.name_edit.setPlaceholderText("歌单名称")
        form.addRow("名称", self.name_edit)

        self.description_edit = QTextEdit()
        self.description_edit.setAcceptRichText(False)
        self.description_edit.setPlaceholderText("歌单描述（可选）")
        self.description_edit.setFixedHeight(100)
        form.addRow("描述", self.description_edit)
        outer.addLayout(form)

        cover_row = QHBoxLayout()
        cover_row.setSpacing(14)
        self.cover_preview = QLabel("网易云\n默认")
        self.cover_preview.setObjectName("coverPreview")
        self.cover_preview.setAlignment(Qt.AlignCenter)
        self.cover_preview.setFixedSize(128, 128)
        cover_row.addWidget(self.cover_preview)

        cover_actions = QVBoxLayout()
        cover_actions.setSpacing(8)
        cover_title = QLabel("歌单封面")
        cover_actions.addWidget(cover_title)
        self.cover_name = QLabel("未选择图片")
        self.cover_name.setObjectName("muted")
        self.cover_name.setWordWrap(True)
        cover_actions.addWidget(self.cover_name)

        self.choose_cover_button = QPushButton("选择图片")
        self.choose_cover_button.clicked.connect(self._choose_cover)
        cover_actions.addWidget(self.choose_cover_button)
        self.clear_cover_button = QPushButton("使用默认封面")
        self.clear_cover_button.clicked.connect(self._clear_cover)
        self.clear_cover_button.hide()
        cover_actions.addWidget(self.clear_cover_button)
        cover_actions.addStretch(1)
        cover_row.addLayout(cover_actions, 1)
        outer.addLayout(cover_row)

        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        outer.addWidget(self.status)

        self.buttons = QDialogButtonBox(
            QDialogButtonBox.Cancel | QDialogButtonBox.Ok
        )
        self.cancel_button = self.buttons.button(QDialogButtonBox.Cancel)
        self.submit_button = self.buttons.button(QDialogButtonBox.Ok)
        self.cancel_button.setText("取消")
        self.submit_button.setText("创建")
        self.submit_button.setObjectName("primary")
        self.buttons.rejected.connect(self.reject)
        self.buttons.accepted.connect(self._submit)
        outer.addWidget(self.buttons)

        self.name_edit.setFocus()

    def _choose_cover(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择歌单封面",
            "",
            "图片 (*.jpg *.jpeg *.png *.webp *.bmp);;所有文件 (*)",
        )
        if not path:
            return

        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.status.setText("无法预览这张图片，请重新选择。")
            return

        side = min(pixmap.width(), pixmap.height())
        cropped = pixmap.copy(
            (pixmap.width() - side) // 2,
            (pixmap.height() - side) // 2,
            side,
            side,
        )
        self.cover_preview.setPixmap(
            cropped.scaled(
                self.cover_preview.size(),
                Qt.KeepAspectRatio,
                Qt.SmoothTransformation,
            )
        )
        self.cover_path = path
        self.cover_name.setText(Path(path).name)
        self.clear_cover_button.show()
        self.status.clear()

    def _clear_cover(self) -> None:
        self.cover_path = ""
        self.cover_preview.clear()
        self.cover_preview.setText("网易云\n默认")
        self.cover_name.setText("未选择图片")
        self.clear_cover_button.hide()
        self.status.clear()

    def _submit(self) -> None:
        name = self.name_edit.text().strip()
        description = self.description_edit.toPlainText().strip()
        if not name:
            self.status.setText("请输入歌单名称。")
            self.name_edit.setFocus()
            return
        if len(description) > 1000:
            self.status.setText("歌单描述不能超过 1000 个字符。")
            self.description_edit.setFocus()
            return
        self.set_busy(True)
        self.status.setText("正在创建歌单…")
        self.submitted.emit(name, description, self.cover_path)

    def set_busy(self, busy: bool) -> None:
        enabled = not busy
        self.name_edit.setEnabled(enabled)
        self.description_edit.setEnabled(enabled)
        self.choose_cover_button.setEnabled(enabled)
        self.clear_cover_button.setEnabled(enabled)
        self.submit_button.setEnabled(enabled)
        self.cancel_button.setEnabled(enabled)
        self.submit_button.setText("创建中…" if busy else "创建")

    def show_error(self, message: str) -> None:
        self.set_busy(False)
        self.status.setText(message)

    def finish_success(self, message: str, delay_ms: int = 900) -> None:
        self.status.setText(message)
        self.submit_button.setText("已创建")
        QTimer.singleShot(delay_ms, self.accept)


class QrLoginDialog(QDialog):
    login_success = Signal()

    def __init__(self, api: NeteaseApi, pool: QThreadPool, parent=None) -> None:
        super().__init__(parent)
        _apply_theme(THEME_MODE)
        self.api = api
        self.pool = pool
        self.key = ""
        self._checking = False
        self._qr_worker = None
        self._check_worker = None

        self.setWindowTitle("网易云扫码登录")
        self.setFixedSize(380, 470)
        self.setStyleSheet(f"""
            QDialog {{
                background: {BACKGROUND};
                font-family: "Microsoft YaHei UI";
            }}
            QLabel#title {{ font-size:18px; font-weight:700; color:{TEXT}; }}
            QLabel#hint {{ font-size:12px; color:{MUTED}; }}
            QPushButton {{
                background: {CONTROL};
                color: {TEXT};
                border: none;
                border-radius: 7px;
                padding: 9px 12px;
            }}
            QPushButton:hover {{ background: {HOVER}; }}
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
        self.popup = PlaylistPopup(
            self.config.theme_mode,
            self.config.wallpaper_path,
        )

        self.track: Track | None = None
        self._track_request_serial = 0
        self._cover_request_key = ""
        self._cover_download_worker = None
        self._create_playlist_worker = None
        self._create_playlist_dialog: CreatePlaylistDialog | None = None
        self._player_state_worker = None
        self._volume_worker = None
        self._seek_worker = None
        self._pending_volume: tuple[int, int] | None = None

        self._prefetch_track: Track | None = None
        self._prefetch_track_key = ""
        self._prefetch_cover_data = b""
        self._prefetch_track_worker = None

        self.playlists: list[Playlist] = []
        self.api_ready = False
        self._api_worker = None
        self._api_error_message = ""
        self._api_retry_scheduled = False
        self._api_retry_count = 0

        # Keep every background worker alive until its finished signal fires.
        self._workers: set[FunctionWorker] = set()
        self._netease_boot_worker = None
        self._netease_boot_error = ""
        self._precision_restart_attempted = False
        self._precision_restart_worker = None

        self.ball.clicked.connect(self.open_popup)
        self.ball.login_requested.connect(self.open_login)
        self.ball.restart_requested.connect(self.restart_netease)
        self.ball.autostart_toggle_requested.connect(self.toggle_autostart)
        self.ball.precision_toggle_requested.connect(
            self.toggle_precision_recognition
        )
        self.ball.quit_requested.connect(self.quit)
        self.ball.position_changed.connect(self._on_ball_position_changed)

        self._connect_popup(self.popup)

        self.ball.set_autostart_enabled(is_autostart_enabled())
        self.ball.set_precision_enabled(
            self.config.auto_precise_recognition
        )

        self._restore_ball_position()

        self.process_timer = QTimer()
        self.process_timer.setInterval(1200)
        self.process_timer.timeout.connect(self.refresh_process_state)
        self.process_timer.start()

        self.player_state_timer = QTimer()
        self.player_state_timer.setInterval(850)
        self.player_state_timer.timeout.connect(self._refresh_player_state)
        self.player_state_timer.start()

        self.volume_debounce_timer = QTimer()
        self.volume_debounce_timer.setSingleShot(True)
        self.volume_debounce_timer.setInterval(120)
        self.volume_debounce_timer.timeout.connect(self._flush_volume_request)

        self._start_api_background()
        QTimer.singleShot(300, self._initial_netease_launch)
        self.refresh_process_state()

    def _connect_popup(self, popup: PlaylistPopup) -> None:
        popup.playlist_selected.connect(self.add_to_playlist)
        popup.playback_requested.connect(self.handle_playback)
        popup.volume_requested.connect(self.set_volume)
        popup.seek_requested.connect(self.seek_to)
        popup.login_requested.connect(self.open_login)
        popup.refresh_requested.connect(self.refresh_popup)
        popup.download_cover_requested.connect(self.download_cover)
        popup.cover_retry_requested.connect(self.retry_current_cover)
        popup.create_playlist_requested.connect(self.open_create_playlist)
        popup.restart_requested.connect(self.restart_netease)
        popup.theme_requested.connect(self.set_theme)
        popup.wallpaper_changed.connect(self.config.set_wallpaper_path)

    def set_theme(self, mode: str) -> None:
        mode = str(mode or "light").lower()
        if mode not in {"light", "dark", "lake"} or mode == self.config.theme_mode:
            return

        old_popup = self.popup
        # Theme changes originate from the visible popup's toolbar. QMenu can
        # momentarily hide a Qt.Popup before the action signal is delivered,
        # so reopen deliberately instead of trusting isVisible() here.
        was_visible = True
        old_popup.hide()
        self.config.set_theme_mode(mode)

        self.popup = PlaylistPopup(
            mode,
            self.config.wallpaper_path,
        )
        self._connect_popup(self.popup)
        old_popup.deleteLater()

        if was_visible:
            QTimer.singleShot(0, self.open_popup)

    def _restore_ball_position(self) -> None:
        x = self.config.data.get("ball_x")
        y = self.config.data.get("ball_y")

        if isinstance(x, int) and isinstance(y, int):
            position = self._clamp_ball_position(x, y)
            self.ball.move(position)
            if position.x() != x or position.y() != y:
                self.config.set_ball_position(position.x(), position.y())
            return

        area = QApplication.primaryScreen().availableGeometry()
        self.ball.move(
            area.right() - FloatingBall.SIZE - 28,
            area.bottom() - FloatingBall.SIZE - 70,
        )

    def _clamp_ball_position(self, x: int, y: int) -> QPoint:
        center = QPoint(
            int(x) + FloatingBall.SIZE // 2,
            int(y) + FloatingBall.SIZE // 2,
        )
        screen = QApplication.screenAt(center) or QApplication.primaryScreen()
        area = screen.availableGeometry()
        return QPoint(
            max(area.left(), min(int(x), area.right() - FloatingBall.SIZE + 1)),
            max(area.top(), min(int(y), area.bottom() - FloatingBall.SIZE + 1)),
        )

    def _on_ball_position_changed(self, x: int, y: int) -> None:
        position = self._clamp_ball_position(x, y)
        if position != self.ball.pos():
            self.ball.move(position)
        self.config.set_ball_position(position.x(), position.y())

    def _run_worker(self, worker: FunctionWorker) -> FunctionWorker:
        """Start a worker while keeping a strong Python reference."""
        self._workers.add(worker)

        def release() -> None:
            self._workers.discard(worker)

        worker.signals.finished.connect(release)
        self.pool.start(worker)
        return worker

    def _start_api_background(self) -> None:
        if self.api_ready or self._api_worker is not None:
            return

        self._api_retry_scheduled = False
        self._api_worker = FunctionWorker(self.api_server.start)
        self._api_worker.signals.result.connect(self._on_api_ready)
        self._api_worker.signals.error.connect(self._on_api_error)
        self._run_worker(self._api_worker)

    def _on_api_ready(self, result=None) -> None:
        self.api_ready = True
        self._api_worker = None
        self._api_error_message = ""
        self._api_retry_scheduled = False
        self._api_retry_count = 0

        # If the panel is already open, recover immediately instead of making
        # the user close/re-open the floating ball.
        if self.popup.isVisible() and self.config.get_cookie():
            self._load_playlists()

    def _schedule_api_retry(self) -> None:
        if self.api_ready or self._api_worker is not None:
            return
        if self._api_retry_scheduled:
            return

        delays_ms = (2000, 5000, 10000, 20000)
        index = min(self._api_retry_count, len(delays_ms) - 1)
        delay = delays_ms[index]
        self._api_retry_count += 1
        self._api_retry_scheduled = True

        QTimer.singleShot(delay, self._retry_api_start)

    def _retry_api_start(self) -> None:
        self._api_retry_scheduled = False
        if not self.api_ready and self._api_worker is None:
            self._start_api_background()

    def _on_api_error(self, message: str) -> None:
        self.api_ready = False
        self._api_worker = None
        self._api_error_message = str(message or "收藏服务启动失败。")

        # Cold boot can temporarily delay Node/module startup. Keep retrying
        # with a bounded backoff instead of getting stuck forever.
        self._schedule_api_retry()

        if self.popup.isVisible():
            first_line = self._api_error_message.splitlines()[0]
            self.popup.set_status(
                f"收藏服务启动失败，正在自动重试… {first_line}"
            )

    def _initial_netease_launch(self) -> None:
        """
        Remember the executable early. refresh_process_state() owns the
        one-shot precise-recognition transition for each CloudMusic lifetime.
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

            precise = cdp_port_open(
                self.config.cdp_port,
                timeout=0.03,
            )
            self.ball.set_channel_ready(precise)
            if not self.ball.isVisible():
                self.ball.show()
                self.ball.raise_()

            if (
                self.config.auto_precise_recognition
                and not precise
                and not self._precision_restart_attempted
                and self._precision_restart_worker is None
            ):
                self._start_precision_restart()

            self._prefetch_now_playing()
        else:
            if self._precision_restart_worker is None:
                self._precision_restart_attempted = False
            self._prefetch_track = None
            self._prefetch_track_key = ""
            self._prefetch_cover_data = b""
            self.popup.hide()
            self.ball.hide()

    def _start_precision_restart(self) -> None:
        self._precision_restart_attempted = True
        self._netease_boot_error = ""

        if self.popup.isVisible():
            self.popup.set_status("正在启用网易云精确歌曲识别…")

        worker = FunctionWorker(restart_with_cdp, self.config)
        self._precision_restart_worker = worker
        worker.signals.result.connect(self._on_boot_netease_ready)
        worker.signals.error.connect(self._on_boot_netease_error)
        worker.signals.finished.connect(self._finish_precision_restart)
        self._run_worker(worker)

    def _finish_precision_restart(self) -> None:
        self._precision_restart_worker = None
        QTimer.singleShot(250, self.refresh_process_state)

    def _prefetch_now_playing(self) -> None:
        if self._prefetch_track_worker is not None:
            return

        worker = FunctionWorker(get_now_playing, self.config)
        self._prefetch_track_worker = worker
        worker.signals.result.connect(self._on_prefetched_track)
        worker.signals.finished.connect(
            lambda: setattr(self, "_prefetch_track_worker", None)
        )
        self._run_worker(worker)

    def _on_prefetched_track(self, track: Track) -> None:
        if not isinstance(track, Track):
            return

        key = _cover_request_identity(track)
        if not key.strip("|") or key == self._prefetch_track_key:
            return

        self._prefetch_track = track
        self._prefetch_track_key = key
        self._prefetch_cover_data = b""

        worker = FunctionWorker(self.cover_service.fetch_result, track)
        worker.signals.result.connect(
            lambda result, request_key=key:
                self._on_prefetched_cover(request_key, result)
        )
        self._run_worker(worker)

    def _on_prefetched_cover(
        self,
        request_key: str,
        result: dict,
    ) -> None:
        if request_key != self._prefetch_track_key:
            return

        data = result.get("data") if isinstance(result, dict) else b""
        if isinstance(data, (bytes, bytearray)) and data:
            self._prefetch_cover_data = bytes(data)
        else:
            self._prefetch_cover_data = b""

    def _position_popup(self) -> None:
        self.popup.prepare_for_open()
        screen = (
            QApplication.screenAt(self.ball.geometry().center())
            or QApplication.primaryScreen()
        )
        area = screen.availableGeometry()
        target_width = self.popup.width()
        target_height = self.popup.height()
        x = area.left() + (area.width() - target_width) // 2
        y = area.top() + (area.height() - target_height) // 2
        self.popup.move(x, y)

    def open_popup(self) -> None:
        self.popup.reset_for_open()

        if self._prefetch_track is not None:
            self.track = self._prefetch_track
            self.popup.set_track(self._prefetch_track)
            self._cover_request_key = self._prefetch_track_key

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
        self._refresh_player_state()

    def refresh_popup(self) -> None:
        self._load_track()

        if self.config.get_cookie() and self.api_ready:
            self._load_playlists()
        elif not self.config.get_cookie():
            self.popup.set_login_needed()
        else:
            # A click on the floating ball is also a recovery opportunity.
            # If a previous cold-boot attempt failed and no retry is currently
            # running, restart the local service immediately.
            if self._api_worker is None and not self._api_retry_scheduled:
                self._start_api_background()

            if self._api_error_message:
                first_line = self._api_error_message.splitlines()[0]
                self.popup.set_status(
                    f"收藏服务正在恢复并自动重试… {first_line}"
                )
            else:
                self.popup.set_status("收藏服务正在启动，请稍候几秒…")

    def _load_track(self) -> None:
        self._track_request_serial += 1
        request_serial = self._track_request_serial
        worker = FunctionWorker(get_now_playing, self.config)
        worker.signals.result.connect(
            lambda track, serial=request_serial: self._on_track(serial, track)
        )
        worker.signals.error.connect(
            lambda message, serial=request_serial:
                self._on_track_error(serial, message)
        )
        self._run_worker(worker)

    def _on_track(self, request_serial: int, track: Track) -> None:
        if request_serial != self._track_request_serial:
            return
        self.track = track
        self.popup.set_track(track)
        self._load_cover(track)
        self._refresh_player_state()

    def _load_cover(self, track: Track) -> None:
        # Artwork is intentionally a second-stage, non-blocking task. Song
        # text and playlists are already visible before this worker finishes.
        key = _cover_request_identity(track)
        if key != self._cover_request_key:
            self.popup.cover.set_loading()
            self.popup.cover.setToolTip("正在获取当前歌曲封面…")
        self._cover_request_key = key

        worker = FunctionWorker(self.cover_service.fetch_result, track)
        worker.signals.result.connect(
            lambda result, request_key=key:
                self._on_cover(request_key, result)
        )
        worker.signals.error.connect(
            lambda message, request_key=key:
                self._on_cover_error(request_key, message)
        )
        self._run_worker(worker)

    def _on_cover(self, request_key: str, result: dict) -> None:
        # Ignore a late response from a song that is no longer current.
        if request_key != self._cover_request_key:
            return

        data = result.get("data") if isinstance(result, dict) else b""
        message = str(result.get("message") or "") if isinstance(result, dict) else ""
        if isinstance(data, (bytes, bytearray)) and data:
            self.popup.set_cover_data(bytes(data))
            self.popup.cover.setToolTip("当前歌曲封面")
        else:
            self.popup.cover.set_unavailable(
                message or "当前歌曲没有可可靠确认的封面。",
                error=False,
            )

    def _on_cover_error(self, request_key: str, message: str) -> None:
        if request_key != self._cover_request_key:
            return
        self.popup.cover.set_unavailable(
            str(message or "当前歌曲封面读取失败。"),
            error=True,
        )

    def retry_current_cover(self) -> None:
        if self.track is None:
            return
        self.popup.cover.set_loading()
        self.popup.cover.setToolTip("正在重新获取当前歌曲封面…")
        self._load_cover(self.track)

    def _on_track_error(self, request_serial: int, message: str) -> None:
        if request_serial != self._track_request_serial:
            return
        self.track = None

        if self._netease_boot_error and "尚未监听" in message:
            message = f"{message} 自动启动信息：{self._netease_boot_error}"

        self.popup.set_track_error(
            message,
            can_repair=False,
        )
        self.popup.cover.set_unavailable("未读取到当前歌曲。", error=True)
        self.popup.set_player_controls_available(False)

    def _refresh_player_state(self) -> None:
        if not self.popup.isVisible() or self._player_state_worker is not None:
            return
        if not cdp_port_open(self.config.cdp_port, timeout=0.03):
            self.popup.set_player_controls_available(False)
            self.popup.progress_slider.setToolTip(
                "需要启用精确识别才能控制播放进度"
            )
            self.popup.volume_slider.setToolTip(
                "需要启用精确识别才能调节网易云音量"
            )
            return

        worker = FunctionWorker(read_player_state, self.config.cdp_port)
        self._player_state_worker = worker
        worker.signals.result.connect(self._on_player_state)
        worker.signals.error.connect(self._on_player_state_error)
        worker.signals.finished.connect(
            lambda: setattr(self, "_player_state_worker", None)
        )
        self._run_worker(worker)

    def _on_player_state(self, state: PlayerState) -> None:
        if not isinstance(state, PlayerState) or not self.popup.isVisible():
            return
        if (
            self.track is not None
            and self.track.netease_id
            and state.song_id != self.track.netease_id
        ):
            return
        self.popup.progress_slider.setToolTip("播放进度")
        self.popup.set_player_state(state)

    def _on_player_state_error(self, message: str) -> None:
        if not self.popup.isVisible():
            return
        self.popup.set_player_controls_available(False)
        detail = str(message or "网易云播放器控制暂不可用。")
        self.popup.progress_slider.setToolTip(detail)
        self.popup.volume_slider.setToolTip(detail)

    def set_volume(self, volume_percent: int) -> None:
        song_id = int(self.track.netease_id or 0) if self.track else 0
        if song_id <= 0:
            self.popup.set_status("当前歌曲没有精确 ID，无法调节网易云音量。")
            return
        self._pending_volume = (
            max(0, min(100, int(volume_percent))),
            song_id,
        )
        self.volume_debounce_timer.start()

    def _flush_volume_request(self) -> None:
        if self._volume_worker is not None or self._pending_volume is None:
            return

        volume_percent, song_id = self._pending_volume
        self._pending_volume = None
        worker = FunctionWorker(
            set_player_volume,
            self.config.cdp_port,
            volume_percent,
            song_id,
        )
        self._volume_worker = worker
        worker.signals.error.connect(
            lambda message: self.popup.set_status(
                f"网易云音量调节失败：{message}",
                "error",
            )
        )
        worker.signals.finished.connect(self._finish_volume_request)
        self._run_worker(worker)

    def _finish_volume_request(self) -> None:
        self._volume_worker = None
        if self._pending_volume is not None:
            self.volume_debounce_timer.start(40)
        else:
            QTimer.singleShot(120, self._refresh_player_state)

    def seek_to(self, position_seconds: int) -> None:
        if self._seek_worker is not None:
            return
        song_id = int(self.track.netease_id or 0) if self.track else 0
        if song_id <= 0:
            self.popup.set_status("当前歌曲没有精确 ID，无法拖动播放进度。")
            return

        worker = FunctionWorker(
            seek_player,
            self.config.cdp_port,
            float(position_seconds),
            song_id,
        )
        self._seek_worker = worker
        self.popup.progress_slider.setEnabled(False)
        worker.signals.result.connect(
            lambda _result=None: self.popup.set_status(
                f"已跳转到 {self.popup._format_time(position_seconds)}。",
                "success",
            )
        )
        worker.signals.error.connect(
            lambda message: self.popup.set_status(
                f"播放进度调整失败：{message}",
                "error",
            )
        )
        worker.signals.finished.connect(self._finish_seek_request)
        self._run_worker(worker)

    def _finish_seek_request(self) -> None:
        self._seek_worker = None
        QTimer.singleShot(160, self._refresh_player_state)

    def download_cover(self) -> None:
        if self.track is None:
            self.popup._on_cover_download_error('当前还没有可下载的歌曲封面。')
            self.popup._finish_cover_download()
            return

        if self._cover_download_worker is not None:
            self.popup._on_cover_download_error('原始封面正在下载，请稍候…')
            self.popup._finish_cover_download()
            return

        worker = FunctionWorker(self.cover_service.save_original_download, self.track)
        self._cover_download_worker = worker

        worker.signals.result.connect(
            self.popup._on_cover_download_saved,
            Qt.QueuedConnection,
        )
        worker.signals.error.connect(
            self.popup._on_cover_download_error,
            Qt.QueuedConnection,
        )
        worker.signals.finished.connect(
            self.popup._finish_cover_download,
            Qt.QueuedConnection,
        )
        worker.signals.finished.connect(
            lambda: setattr(self, '_cover_download_worker', None)
        )

        self._run_worker(worker)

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
            return

        # If the local sidecar died after the GUI was already running,
        # transition back to startup mode and recover it automatically.
        if "收藏服务" in message and (
            "未就绪" in message
            or "启动" in message
        ):
            self.api_ready = False
            self._api_error_message = message
            if self._api_worker is None:
                self._start_api_background()
            self.popup.set_status("收藏服务已断开，正在自动恢复…")
            return

        self.popup.set_status(message)

    def open_create_playlist(self) -> None:
        if not self.api_ready:
            self.popup.set_status("收藏服务尚未就绪。")
            return
        if not self.config.get_cookie():
            self.popup.set_login_needed()
            return
        if self._create_playlist_dialog is not None:
            self._create_playlist_dialog.raise_()
            return

        dialog = CreatePlaylistDialog(self.ball)
        self._create_playlist_dialog = dialog
        dialog.submitted.connect(
            lambda name, description, cover_path, target=dialog:
            self._submit_create_playlist(
                target,
                name,
                description,
                cover_path,
            )
        )

        dialog.exec()
        self._create_playlist_dialog = None
        dialog.deleteLater()

        # PlaylistPopup uses Qt.Popup and closes when the modal dialog takes
        # focus. Return the user to the picker after both create and cancel.
        self.open_popup()

    def _submit_create_playlist(
        self,
        dialog: CreatePlaylistDialog,
        name: str,
        description: str,
        cover_path: str,
    ) -> None:
        if self._create_playlist_worker is not None:
            dialog.show_error("已有歌单正在创建，请稍候。")
            return

        worker = FunctionWorker(
            self.api.create_playlist,
            name,
            description,
            cover_path,
        )
        self._create_playlist_worker = worker
        worker.signals.result.connect(
            lambda result, target=dialog:
            self._on_playlist_created(target, result)
        )
        worker.signals.error.connect(dialog.show_error)
        worker.signals.finished.connect(
            lambda: setattr(self, "_create_playlist_worker", None)
        )
        self._run_worker(worker)

    def _on_playlist_created(
        self,
        dialog: CreatePlaylistDialog,
        result: dict,
    ) -> None:
        playlist = result.get("playlist") if isinstance(result, dict) else None
        if not isinstance(playlist, Playlist):
            dialog.show_error("歌单已提交创建，但返回结果无法识别。")
            return

        self.playlists = [
            playlist,
            *(item for item in self.playlists if item.id != playlist.id),
        ]
        self.config.remember_playlist(playlist.id)

        warnings = result.get("warnings") or []
        if warnings:
            detail = "；".join(str(item) for item in warnings if item)
            dialog.finish_success(
                f"歌单「{playlist.name}」已创建，但部分资料未更新：{detail}",
                delay_ms=2600,
            )
        else:
            dialog.finish_success(f"歌单「{playlist.name}」已创建 ✓")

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
        if self._precision_restart_worker is not None:
            self.popup.set_status("网易云精确识别正在启用，请稍候…")
            return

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

        self._precision_restart_attempted = True
        worker = FunctionWorker(restart_with_cdp, self.config)
        self._precision_restart_worker = worker
        worker.signals.result.connect(self._on_restart_success)
        worker.signals.error.connect(self._on_restart_error)
        worker.signals.finished.connect(lambda: self.popup.set_busy(False))
        worker.signals.finished.connect(self._finish_precision_restart)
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
            QTimer.singleShot(120, self._refresh_player_state)
            return
        self.popup.set_status("已切换上一首。" if action == "previous" else "已切换下一首。")
        QTimer.singleShot(260, self._load_track)
        QTimer.singleShot(700, self._prefetch_now_playing)

    def _on_playback_error(self, message: str) -> None:
        self.popup.set_status(f"播放控制失败：{message}", "error")

    def add_to_playlist(self, playlist_id: object, playlist_name: str) -> None:
        try:
            playlist_id = int(playlist_id)
        except (TypeError, ValueError, OverflowError):
            self.popup.set_playlist_result(False)
            self.popup.set_status("歌单 ID 无效，无法执行收藏。", "error")
            return

        if self.track is None:
            self.popup.set_playlist_result(False)
            self.popup.set_status("还没有读取到当前歌曲。", "error")
            return
        if not self.api_ready:
            self.popup.set_playlist_result(False)
            self.popup.set_status("收藏服务尚未就绪。", "error")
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
        self.popup.set_playlist_result(True)

        resolution = result.get("resolution")
        if resolution in ("search", "search-retry"):
            self.popup.set_status(
                f"✓ 已收藏到「{playlist_name}」 · 已自动校正歌曲 ID",
                "success",
            )
        else:
            self.popup.set_status(f"✓ 已收藏到「{playlist_name}」", "success")

        # Drop the cached list so next open gets fresh counts/permissions.
        self.playlists = []
        QTimer.singleShot(1500, self.popup.hide)

    def _on_add_error(self, message: str) -> None:
        self.popup.set_playlist_result(False)
        self.popup.set_status(message, "error")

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

    def toggle_precision_recognition(self) -> None:
        enabled = not self.config.auto_precise_recognition
        self.config.set_auto_precise_recognition(enabled)
        self.ball.set_precision_enabled(enabled)

        if enabled:
            self._precision_restart_attempted = False
            message = "已开启自动精确识别。网易云将重新启动一次。"
            self.refresh_process_state()
        else:
            message = "已关闭自动精确识别。当前网易云不会被自动重启。"

        if self.popup.isVisible():
            self.popup.set_status(message)
        else:
            QMessageBox.information(self.ball, "自动精确识别", message)

    def quit(self) -> None:
        self.api_server.stop()
        self.app.quit()
