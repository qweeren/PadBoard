"""PadBoard: an on-screen Xbox 360 controller that never takes focus from the game."""

import ctypes
import math
import sys
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRect, QRectF, QSettings, Qt, QUrl
from PySide6.QtGui import QColor, QDesktopServices, QFont, QIcon, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from vigem import BusNotFound, Gamepad, ViGEmError

VIGEMBUS_URL = "https://github.com/nefarius/ViGEmBus/releases/latest"

BACKGROUND = QColor("#101114")
SURFACE = QColor("#1E2025")
HOVER = QColor("#2B2E35")
LINE = QColor("#3A3E47")
TEXT = QColor("#C9CDD6")
ACCENT = QColor("#FF6A2B")

TEXT_FONT = "Segoe UI"
ICON_FONT = "Segoe MDL2 Assets"

# The layout is drawn in these units and multiplied by the user's scale.
WIDTH, HEIGHT = 680, 400
HEADER = 40
MIN_SCALE, MAX_SCALE = 0.6, 2.0
MIN_OPACITY = 0.3

STICK_RADIUS = 54
KNOB_RADIUS = 30
STICK_TRAVEL = 34
STICK_DEADZONE = 0.15
STICKS = {"left": QPointF(132, 208), "right": QPointF(445, 312)}

DPAD = QRectF(183, 260, 104, 104)
SLIDER = QRectF(430, 10, 100, 20)

GWL_EXSTYLE = -20
WS_EX_APPWINDOW = 0x00040000


@dataclass
class Button:
    path: QPainterPath
    label: str
    size: int = 13
    font: str = TEXT_FONT


def box(x, y, w, h, label, size=13, font=TEXT_FONT):
    path = QPainterPath()
    path.addRect(x, y, w, h)
    return Button(path, label, size, font)


def disc(x, y, radius, label, size=18, font=TEXT_FONT):
    path = QPainterPath()
    path.addEllipse(QPointF(x, y), radius, radius)
    return Button(path, label, size, font)


BUTTONS = {
    "lt": box(67, 58, 130, 36, "LT"),
    "lb": box(67, 102, 130, 28, "LB"),
    "rt": box(483, 58, 130, 36, "RT"),
    "rb": box(483, 102, 130, 28, "RB"),
    "back": box(262, 192, 44, 28, "\uEECA", 15, ICON_FONT),
    "guide": disc(340, 206, 24, "\uE7FC", 22, ICON_FONT),
    "start": box(374, 192, 44, 28, "\uEDE3", 15, ICON_FONT),
    "y": disc(548, 166, 23, "Y"),
    "x": disc(506, 208, 23, "X"),
    "b": disc(590, 208, 23, "B"),
    "a": disc(548, 250, 23, "A"),
    "l3": box(107, 298, 50, 28, "L3"),
    "r3": box(523, 298, 50, 28, "R3"),
}

TOOLS = {
    "hold": box(350, 0, 64, HEADER, "HOLD", 12),
    "smaller": box(544, 0, 30, HEADER, "\uE738", 11, ICON_FONT),
    "larger": box(574, 0, 30, HEADER, "\uE710", 11, ICON_FONT),
    "minimize": box(608, 0, 36, HEADER, "\uE921", 10, ICON_FONT),
    "close": box(644, 0, 36, HEADER, "\uE8BB", 10, ICON_FONT),
}


def dpad_arm(direction):
    third = DPAD.width() / 3
    column, row = {"up": (1, 0), "down": (1, 2), "left": (0, 1), "right": (2, 1)}[direction]
    return QRectF(DPAD.x() + column * third, DPAD.y() + row * third, third, third)


def dpad_directions(pos):
    """Corners of the D-pad's bounding square press two directions at once."""
    x = (pos.x() - DPAD.center().x()) / DPAD.width()
    y = (pos.y() - DPAD.center().y()) / DPAD.height()
    directions = set()
    if abs(x) > 1 / 6:
        directions.add("right" if x > 0 else "left")
    if abs(y) > 1 / 6:
        directions.add("down" if y > 0 else "up")
    return directions


def hit_test(pos):
    for name, center in STICKS.items():
        if math.hypot(pos.x() - center.x(), pos.y() - center.y()) <= STICK_RADIUS:
            return "stick", name
    if DPAD.contains(pos):
        return "dpad", None
    if SLIDER.contains(pos):
        return "slider", None
    for kind, group in (("button", BUTTONS), ("tool", TOOLS)):
        for name, button in group.items():
            if button.path.contains(pos):
                return kind, name
    return "window", None


class PadWindow(QWidget):
    def __init__(self, gamepad):
        super().__init__(
            None,
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowMinimizeButtonHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowDoesNotAcceptFocus,  # WS_EX_NOACTIVATE
        )
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_TranslucentBackground)  # grayscale text: ClearType fringes thin icons
        self.setWindowTitle("PadBoard")
        self.setMouseTracking(True)

        self.gamepad = gamepad
        self.hold_mode = False
        self.held = set()
        self.pressed = set()
        self.sticks = {name: (0.0, 0.0) for name in STICKS}
        self.hover = ("window", None)
        self.grab = None
        self.grab_button = None
        self.grab_holds = False
        self.drag_offset = None

        self.settings = QSettings("PadBoard", "PadBoard")
        self.set_scale(self.settings.value("scale", 1.0, float))
        self.set_opacity(self.settings.value("opacity", 1.0, float))
        self.restore_position()
        self.show_in_taskbar()

    def show_in_taskbar(self):
        """Windows hides WS_EX_NOACTIVATE windows from the taskbar, leaving no way to un-minimize."""
        user32 = ctypes.windll.user32
        hwnd = ctypes.c_void_p(self.winId())
        style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_APPWINDOW)

    def restore_position(self):
        saved = self.settings.value("position")
        if saved is not None:
            center = QRect(saved, self.size()).center()
            if any(screen.availableGeometry().contains(center) for screen in QApplication.screens()):
                self.move(saved)
                return
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.center().x() - self.width() // 2, area.bottom() - self.height() - 24)

    def set_scale(self, scale):
        self.scale = min(MAX_SCALE, max(MIN_SCALE, round(scale, 1)))
        self.setFixedSize(round(WIDTH * self.scale), round(HEIGHT * self.scale))

    def set_opacity(self, opacity):
        self.opacity = min(1.0, max(MIN_OPACITY, opacity))
        self.setWindowOpacity(self.opacity)

    # Input

    def mousePressEvent(self, event):
        if self.grab or event.button() not in (Qt.LeftButton, Qt.RightButton):
            return
        pos = event.position() / self.scale
        self.grab = kind, name = hit_test(pos)
        self.grab_button = event.button()
        self.grab_holds = self.hold_mode or event.button() == Qt.RightButton

        if kind == "button":
            self.press({name})
        elif kind == "dpad":
            self.press(dpad_directions(pos))
        elif kind == "stick":
            self.move_stick(name, pos)
        elif kind == "slider":
            self.move_slider(pos)
        elif kind == "window":
            self.drag_offset = event.globalPosition().toPoint() - self.pos()
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position() / self.scale
        if self.grab is None:
            hover = hit_test(pos)
            if hover != self.hover:
                self.hover = hover
                self.update()
            return

        kind, name = self.grab
        if kind == "stick":
            self.move_stick(name, pos)
        elif kind == "dpad" and not self.grab_holds:
            self.press(dpad_directions(pos))
        elif kind == "slider":
            self.move_slider(pos)
        elif kind == "window":
            self.move(event.globalPosition().toPoint() - self.drag_offset)

    def mouseReleaseEvent(self, event):
        if self.grab is None or event.button() != self.grab_button:
            return
        kind, name = self.grab
        self.grab = None
        self.pressed = set()
        if kind == "stick" and not (self.grab_holds and math.hypot(*self.sticks[name]) > STICK_DEADZONE):
            self.sticks[name] = (0.0, 0.0)
        self.hover = hit_test(event.position() / self.scale)
        self.send()
        if kind == "tool" and self.hover == (kind, name):
            self.use_tool(name)

    def leaveEvent(self, event):
        self.hover = ("window", None)
        self.update()

    def closeEvent(self, event):
        self.settings.setValue("position", self.pos())
        self.settings.setValue("scale", self.scale)
        self.settings.setValue("opacity", self.opacity)

    def press(self, names):
        if self.grab_holds:
            self.held ^= names
        else:
            self.held -= names
            self.pressed = names
        self.send()

    def move_stick(self, name, pos):
        center = STICKS[name]
        x = (pos.x() - center.x()) / STICK_TRAVEL
        y = (center.y() - pos.y()) / STICK_TRAVEL
        length = max(1.0, math.hypot(x, y))
        self.sticks[name] = (x / length, y / length)
        self.send()

    def move_slider(self, pos):
        fraction = (pos.x() - SLIDER.x()) / SLIDER.width()
        self.set_opacity(MIN_OPACITY + fraction * (1 - MIN_OPACITY))
        self.update()

    def use_tool(self, name):
        if name == "hold":
            self.hold_mode = not self.hold_mode
            if not self.hold_mode:
                self.held.clear()
                self.sticks = {stick: (0.0, 0.0) for stick in STICKS}
                self.send()
        elif name == "smaller":
            self.set_scale(self.scale - 0.1)
        elif name == "larger":
            self.set_scale(self.scale + 0.1)
        elif name == "minimize":
            self.showMinimized()
        elif name == "close":
            self.close()
        self.update()

    def send(self):
        self.gamepad.update(self.held | self.pressed, self.sticks["left"], self.sticks["right"])
        self.update()

    # Drawing

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(self.scale, self.scale)
        painter.fillRect(QRectF(0, 0, WIDTH, HEIGHT), BACKGROUND)

        self.draw_header(painter)
        active = self.held | self.pressed
        for name, button in BUTTONS.items():
            self.draw_button(painter, button, name in active, self.hover == ("button", name))
        self.draw_dpad(painter, active)
        for name in STICKS:
            self.draw_stick(painter, name)

    def draw_text(self, painter, rect, text, size, font, color, align=Qt.AlignCenter):
        face = QFont(font)
        face.setPixelSize(size)
        if font == TEXT_FONT:
            face.setWeight(QFont.DemiBold)
        painter.setFont(face)
        painter.setPen(color)
        painter.drawText(rect, align, text)

    def draw_header(self, painter):
        self.draw_text(painter, QRectF(16, 0, 200, HEADER), "PadBoard", 13, TEXT_FONT, TEXT,
                       Qt.AlignLeft | Qt.AlignVCenter)
        for name, tool in TOOLS.items():
            if self.hover == ("tool", name):
                painter.fillPath(tool.path, HOVER)
            color = ACCENT if name == "hold" and self.hold_mode else TEXT
            self.draw_text(painter, tool.path.boundingRect(), tool.label, tool.size, tool.font, color)

        middle = SLIDER.center().y()
        fraction = (self.opacity - MIN_OPACITY) / (1 - MIN_OPACITY)
        handle = SLIDER.x() + fraction * SLIDER.width()
        painter.fillRect(QRectF(SLIDER.x(), middle - 1, SLIDER.width(), 2), LINE)
        painter.fillRect(QRectF(SLIDER.x(), middle - 1, handle - SLIDER.x(), 2), TEXT)
        painter.fillRect(QRectF(handle - 3, middle - 7, 6, 14), TEXT)

    def draw_button(self, painter, button, active, hovered):
        painter.setPen(QPen(ACCENT if active else LINE, 1.5))
        painter.setBrush(ACCENT if active else HOVER if hovered else SURFACE)
        painter.drawPath(button.path)
        self.draw_text(painter, button.path.boundingRect(), button.label, button.size, button.font,
                       BACKGROUND if active else TEXT)

    def draw_dpad(self, painter, active):
        third = DPAD.width() / 3
        cross = QPainterPath()
        cross.addRect(DPAD.adjusted(third, 0, -third, 0))
        bar = QPainterPath()
        bar.addRect(DPAD.adjusted(0, third, 0, -third))
        cross = cross.united(bar).simplified()

        painter.fillPath(cross, HOVER if self.hover[0] == "dpad" else SURFACE)
        for direction in active & {"up", "down", "left", "right"}:
            painter.fillRect(dpad_arm(direction), ACCENT)
        painter.strokePath(cross, QPen(LINE, 1.5))
        for direction, glyph in (("up", "\uE70E"), ("down", "\uE70D"), ("left", "\uE76B"), ("right", "\uE76C")):
            color = BACKGROUND if direction in active else TEXT
            self.draw_text(painter, dpad_arm(direction), glyph, 12, ICON_FONT, color)

    def draw_stick(self, painter, name):
        center = STICKS[name]
        x, y = self.sticks[name]
        moved = (x, y) != (0.0, 0.0)
        painter.setPen(QPen(LINE, 1.5))
        painter.setBrush(SURFACE)
        painter.drawEllipse(center, STICK_RADIUS, STICK_RADIUS)

        hovered = self.hover == ("stick", name)
        painter.setPen(QPen(ACCENT, 2.5))
        painter.setBrush(ACCENT if moved else LINE if hovered else HOVER)
        knob = center + QPointF(x, -y) * (STICK_RADIUS - KNOB_RADIUS)
        painter.drawEllipse(knob, KNOB_RADIUS, KNOB_RADIUS)


def show_missing_driver():
    dialog = QMessageBox()
    dialog.setWindowTitle("PadBoard")
    dialog.setText("The ViGEmBus driver isn't installed.")
    dialog.setInformativeText(
        "PadBoard needs it to create the virtual controller. "
        "ViGEmBus is end-of-life but still works.<br><br>"
        f'<a style="color:{ACCENT.name()}" href="{VIGEMBUS_URL}">{VIGEMBUS_URL.removeprefix("https://")}</a>'
        "<br><br>Install it, then start PadBoard again."
    )
    download = dialog.addButton("Download", QMessageBox.AcceptRole)
    dialog.addButton(QMessageBox.Close)
    dialog.exec()
    if dialog.clickedButton() is download:
        QDesktopServices.openUrl(QUrl(VIGEMBUS_URL))


def main():
    app = QApplication(sys.argv)
    app.styleHints().setColorScheme(Qt.ColorScheme.Dark)
    app.setWindowIcon(QIcon(str(Path(__file__).parent / "assets" / "icon.ico")))

    try:
        gamepad = Gamepad()
    except BusNotFound:
        show_missing_driver()
        return 1
    except ViGEmError as error:
        QMessageBox.critical(None, "PadBoard", f"Couldn't create the virtual controller.\n\n{error}")
        return 1

    window = PadWindow(gamepad)
    window.show()
    code = app.exec()
    gamepad.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
