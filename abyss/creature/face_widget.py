"""The creature itself: a transparent, frameless, always-on-top window whose face is drawn
entirely with QPainter. `render_face` is a pure function so it can be tested/offscreen."""
import logging
import math
import time

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal, QPoint
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QGuiApplication, QPainter, QPainterPath, QPen,
                           QPolygonF, QRadialGradient)
from PySide6.QtWidgets import QWidget

from .gesture_detector import Gesture, GestureDetector

log = logging.getLogger(__name__)
LW, LH = 320, 260          # logical drawing space
CX, CY = 160, 130          # face centre in logical space
EYE_X, EYE_Y = 58, -18
EYE_RX, EYE_RY = 30, 40
MOUTH_Y = 56


class Style:
    def __init__(self, base="#35e6ff", accent="#8a5cff", roundness=1.0, glow=1.0):
        self.base = QColor(base)
        self.accent = QColor(accent)
        self.roundness = roundness
        self.glow = glow


def _lerp(a, b, t):
    return a + (b - a) * t


def _color(st, style):
    m = st["tmix"]
    b = style.base
    r = _lerp(b.redF(), st["tr"], m)
    g = _lerp(b.greenF(), st["tg"], m)
    bl = _lerp(b.blueF(), st["tb"], m)
    return QColor.fromRgbF(min(max(r, 0), 1), min(max(g, 0), 1), min(max(bl, 0), 1))


def _alpha(c, a):
    q = QColor(c)
    q.setAlpha(int(max(0, min(255, a))))
    return q


def region_at(x, y):
    """Region name for logical-space point (x, y); None outside the face."""
    x, y = x - CX, y - CY
    if -EYE_X - 38 <= x <= -EYE_X + 38 and EYE_Y - 48 <= y <= EYE_Y + 48:
        return "left_eye"
    if EYE_X - 38 <= x <= EYE_X + 38 and EYE_Y - 48 <= y <= EYE_Y + 48:
        return "right_eye"
    if -110 <= x <= 110 and -112 <= y < EYE_Y - 48:
        return "forehead"
    if -55 <= x <= 55 and MOUTH_Y - 20 <= y <= MOUTH_Y + 30:
        return "mouth"
    if EYE_X + 38 <= x <= 130 or -130 <= x <= -EYE_X - 38:
        if EYE_Y + 20 <= y <= MOUTH_Y + 20:
            return "right_cheek" if x > 0 else "left_cheek"
    if abs(x) <= 125 and -112 <= y <= 95:
        return "body"
    return None


def _eye_shape(rx, ry, roundness):
    path = QPainterPath()
    rect = QRectF(-rx, -ry, 2 * rx, 2 * ry)
    if roundness >= 0.99:
        path.addEllipse(rect)
    else:
        path.addRoundedRect(rect, rx * roundness, ry * roundness)
    return path


def _draw_eye(p, side, st, col, style, t):
    s_asym = st["asym"]
    scale = st["eye_scale"] * (1 + (0.20 * s_asym if side > 0 else -0.10 * s_asym))
    rx = EYE_RX * scale
    ry_full = EYE_RY * scale
    open_i = st["eye_open"]
    arc = st["eye_arc"]
    w = max(0.0, st["wink"] * side)
    if w > 0:
        open_i *= (1 - w)
        arc = max(arc, w)
    ry = ry_full * open_i
    p.save()
    p.translate(side * EYE_X, EYE_Y)

    # arc style (happy ^ or closed ‿), crossfaded with the round eye
    a_arc = min(1.0, abs(arc) * 2.0)
    if a_arc > 0.03:
        path = QPainterPath()
        if arc > 0:
            path.moveTo(-rx * 0.95, ry_full * 0.25)
            path.quadTo(0, -ry_full * 0.95, rx * 0.95, ry_full * 0.25)
        else:
            path.moveTo(-rx * 0.95, -ry_full * 0.1)
            path.quadTo(0, ry_full * 0.55, rx * 0.95, -ry_full * 0.1)
        for wd, al in ((16, 14), (10, 28), (6, 60)):
            p.strokePath(path, QPen(_alpha(col, al * a_arc * style.glow), wd, Qt.SolidLine, Qt.RoundCap))
        p.strokePath(path, QPen(_alpha(col, 255 * a_arc), 5.5, Qt.SolidLine, Qt.RoundCap))
    a_round = 1.0 - a_arc
    if a_round > 0.03 and ry > 1.2:
        eye = _eye_shape(rx, ry, style.roundness)
        clip = eye
        tilt, cover, low = st["lid_tilt"], st["lid_cover"], st["lower_lid"]
        if abs(tilt) > 0.01 or cover > 0.01:
            inner = -side
            top = -ry + cover * 2 * ry * 0.9

            def cut(x):
                return top + tilt * 0.8 * ry * (inner * x / rx)

            poly = QPolygonF([QPointF(-rx - 3, cut(-rx - 3)), QPointF(rx + 3, cut(rx + 3)),
                              QPointF(rx + 3, ry + 5), QPointF(-rx - 3, ry + 5)])
            lid = QPainterPath()
            lid.addPolygon(poly)
            lid.closeSubpath()
            clip = clip.intersected(lid)
        if low > 0.01:
            yl = ry - low * ry * 0.5
            keep = QPainterPath()
            keep.moveTo(-rx - 3, -ry - 5)
            keep.lineTo(rx + 3, -ry - 5)
            keep.lineTo(rx + 3, yl + low * ry * 0.35)
            keep.quadTo(0, yl - low * ry * 0.75, -rx - 3, yl + low * ry * 0.35)
            keep.closeSubpath()
            clip = clip.intersected(keep)
        # bloom
        for wd, al in ((22, 10), (14, 20), (8, 38)):
            p.strokePath(clip, QPen(_alpha(col, al * a_round * style.glow), wd, Qt.SolidLine, Qt.RoundCap,
                                    Qt.RoundJoin))
        grad = QRadialGradient(0, -ry * 0.25, max(rx, ry) * 1.25)
        grad.setColorAt(0.0, _alpha(col.lighter(175), 255 * a_round))
        grad.setColorAt(0.55, _alpha(col, 245 * a_round))
        grad.setColorAt(1.0, _alpha(col.darker(150), 235 * a_round))
        p.fillPath(clip, QBrush(grad))
        p.strokePath(clip, QPen(_alpha(col.lighter(130), 200 * a_round), 2.0))
        # pupil / spiral
        p.save()
        p.setClipPath(clip)
        gx, gy = st["gaze_x"], st["gaze_y"]
        if st["spiral"] > 0.05:
            pen = QPen(_alpha(QColor(6, 20, 34), 235 * st["spiral"]), 3.0, Qt.SolidLine, Qt.RoundCap)
            p.setPen(pen)
            pts = []
            rot = t * 9.0 * side
            for i in range(60):
                th = i * 0.32
                r = 1.1 * th * min(rx, ry_full) / 18.0
                pts.append(QPointF(math.cos(th + rot) * r, math.sin(th + rot) * r))
            for i in range(len(pts) - 1):
                p.drawLine(pts[i], pts[i + 1])
        else:
            pr = rx * (0.22 + 0.5 * st["pupil"])
            px = max(-1, min(1, gx)) * (rx - pr) * 0.75
            py = max(-1, min(1, gy)) * max(ry - pr, 2) * 0.65
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(4, 14, 26, 245))
            p.drawEllipse(QPointF(px, py), pr, pr * 1.05)
            p.setBrush(QColor(255, 255, 255, 235))
            p.drawEllipse(QPointF(px - pr * 0.35, py - pr * 0.38), pr * 0.26, pr * 0.26)
            p.setBrush(QColor(255, 255, 255, 120))
            p.drawEllipse(QPointF(px + pr * 0.30, py + pr * 0.35), pr * 0.12, pr * 0.12)
        p.restore()
    elif a_round > 0.03:
        # fully closed (blinking): a short glowing line
        path = QPainterPath()
        path.moveTo(-rx * 0.9, 0)
        path.quadTo(0, ry_full * 0.12, rx * 0.9, 0)
        p.strokePath(path, QPen(_alpha(col, 230 * a_round), 5.0, Qt.SolidLine, Qt.RoundCap))
    p.restore()


def _draw_brow(p, side, st, col):
    scale = st["eye_scale"]
    asym = st["asym"]
    y = EYE_Y - EYE_RY * scale - 16 - st["brow_y"] * 15
    y += (-asym * 10) if side > 0 else (asym * 4)
    tilt = st["brow_tilt"]
    inner_x = side * EYE_X - side * 26
    outer_x = side * EYE_X + side * 26
    path = QPainterPath()
    path.moveTo(inner_x, y + tilt * 14)
    path.quadTo((inner_x + outer_x) / 2, y - 5 + tilt * 4, outer_x, y - tilt * 6)
    p.strokePath(path, QPen(_alpha(col, 70), 12, Qt.SolidLine, Qt.RoundCap))
    p.strokePath(path, QPen(_alpha(col, 215), 6, Qt.SolidLine, Qt.RoundCap))


def _draw_mouth(p, st, col, style, t):
    c = st["mouth_curve"]
    hw = 68 * st["mouth_width"]
    y0 = MOUTH_Y
    ey = y0 - c * 9
    cy_u = y0 + c * 24
    op = st["mouth_open"]
    if op > 0.06:
        lower = cy_u + op * 55
        path = QPainterPath()
        path.moveTo(-hw, ey)
        path.quadTo(0, cy_u, hw, ey)
        path.quadTo(0, lower, -hw, ey)
        path.closeSubpath()
        for wd, al in ((14, 18), (8, 36)):
            p.strokePath(path, QPen(_alpha(col, al * style.glow), wd, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        g = QRadialGradient(0, (cy_u + lower) / 2, hw)
        g.setColorAt(0, QColor(3, 10, 20, 245))
        g.setColorAt(1, _alpha(col.darker(380), 245))
        p.fillPath(path, QBrush(g))
        p.strokePath(path, QPen(_alpha(col, 245), 4.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        if st["tongue"] > 0.05:
            tp = QPainterPath()
            tx, ty = hw * 0.25, (ey + lower) / 2 + 2
            tp.addRoundedRect(QRectF(tx - 11, ty - 4, 22, 20 * st["tongue"] + 4), 10, 10)
            p.fillPath(tp, QColor(255, 105, 150, int(230 * st["tongue"])))
        return
    wave = st["mouth_wave"]
    pts = []
    n = 26
    for i in range(n + 1):
        u = i / n
        x = _lerp(-hw, hw, u)
        y = (1 - u) ** 2 * ey + 2 * (1 - u) * u * cy_u + u * u * ey
        y += math.sin(u * math.pi * 4 + t * 3.0) * wave * 4.0 * math.sin(u * math.pi)
        pts.append(QPointF(x, y + op * 6))
    path = QPainterPath(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    for wd, al in ((16, 14), (10, 28), (6, 55)):
        p.strokePath(path, QPen(_alpha(col, al * style.glow), wd, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.strokePath(path, QPen(_alpha(col, 240), 5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    if st["tongue"] > 0.05:
        tp = QPainterPath()
        tp.addRoundedRect(QRectF(hw * 0.25 - 11, ey + 8, 22, 22 * st["tongue"]), 10, 10)
        p.fillPath(tp, QColor(255, 105, 150, int(230 * st["tongue"])))


def _drop(p, x, y, size, color):
    path = QPainterPath()
    path.moveTo(x, y - size * 1.4)
    path.cubicTo(x + size, y - size * 0.2, x + size * 0.8, y + size, x, y + size)
    path.cubicTo(x - size * 0.8, y + size, x - size, y - size * 0.2, x, y - size * 1.4)
    p.fillPath(path, color)


def render_face(p, st, style, t, listening=False):
    """Draw the face into logical space (LW x LH)."""
    p.save()
    jit = st["jitter"]
    jx = math.sin(t * 57.0) * jit * 1.6
    jy = math.cos(t * 49.0) * jit * 1.2
    p.translate(CX + jx, CY + st["bob_y"] + jy)
    p.rotate(st.get("lean", 0.0))
    p.scale(st.get("breath", 1.0), st.get("breath", 1.0))
    col = _color(st, style)
    # soft halo
    halo = QRadialGradient(0, 0, 150)
    halo.setColorAt(0.0, _alpha(col, 34 * style.glow))
    halo.setColorAt(0.6, _alpha(style.accent, 12 * style.glow))
    halo.setColorAt(1.0, _alpha(col, 0))
    p.setPen(Qt.NoPen)
    p.setBrush(QBrush(halo))
    p.drawEllipse(QPointF(0, 0), 150, 125)

    if st["blush"] > 0.02:
        for sx in (-1, 1):
            g = QRadialGradient(sx * 90, 28, 30)
            g.setColorAt(0, QColor(255, 110, 170, int(150 * st["blush"])))
            g.setColorAt(1, QColor(255, 110, 170, 0))
            p.setBrush(QBrush(g))
            p.drawEllipse(QPointF(sx * 90, 28), 30, 17)

    for side in (-1, 1):
        _draw_brow(p, side, st, col)
        _draw_eye(p, side, st, col, style, t)
    _draw_mouth(p, st, col, style, t)

    if st["tear"] > 0.03:
        for side in (-1, 1):
            for k in (0.0, 0.5):
                ph = (t * 0.9 + k + (0.13 if side > 0 else 0)) % 1.0
                _drop(p, side * EYE_X + side * 6, EYE_Y + EYE_RY * 0.9 + ph * 70, 4.2,
                      QColor(130, 195, 255, int(st["tear"] * (1 - ph) * 230)))
    if st["sweat"] > 0.03:
        ph = (t * 0.7) % 1.0
        _drop(p, EYE_X + 52, -72 + ph * 48, 5.0, QColor(150, 225, 255, int(st["sweat"] * (1 - ph) * 235)))
    if st["zzz"] > 0.03:
        f = QFont("Segoe UI", 12, QFont.Bold)
        for i, ch in enumerate("zZZ"):
            ph = (t * 0.45 + i * 0.33) % 1.0
            f.setPointSize(11 + i * 4)
            p.setFont(f)
            p.setPen(_alpha(col, st["zzz"] * 220 * (1 - ph)))
            p.drawText(QPointF(100 + i * 14 + ph * 10, -62 - i * 16 - ph * 14), ch)
    p.restore()

    if listening:
        pulse = 0.6 + 0.4 * math.sin(t * 6)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 60, 70, int(255 * pulse)))
        p.drawEllipse(QPointF(LW - 22, 20), 7, 7)
        p.setPen(QColor(255, 120, 130, 230))
        p.setFont(QFont("Segoe UI", 8, QFont.Bold))
        p.drawText(QPointF(LW - 62, 24), "MIC")


class FaceWidget(QWidget):
    gesture = Signal(object)
    ptt = Signal(bool)
    moved = Signal()
    hover = Signal(bool)

    def __init__(self, settings, expressions, animation, style=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.expressions = expressions
        self.animation = animation
        self.style = style or Style()
        self.detector = GestureDetector()
        self.listening = False
        self.lean = 0.0
        self._drag_off = None
        self._drag_target = None
        self._last_pos = None
        self._last = time.monotonic()
        self._clock_t = 0.0
        self.fps_actual = 0.0
        self._apply_flags()
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.apply_size()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._frame)
        self._timer.start(int(1000 / max(5, settings.get("appearance.fps", 30))))

    # ---- window configuration ------------------------------------------------
    def _apply_flags(self):
        s = self.settings
        flags = Qt.FramelessWindowHint | Qt.Tool | Qt.NoDropShadowWindowHint | Qt.WindowDoesNotAcceptFocus
        if s.get("appearance.always_on_top", True):
            flags |= Qt.WindowStaysOnTopHint
        if s.get("appearance.click_through", False):
            flags |= Qt.WindowTransparentForInput
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        if was_visible:
            self.show()

    def apply_size(self):
        size = float(self.settings.get("appearance.size", 1.0))
        self.setFixedSize(int(LW * size), int(LH * size))

    def apply_settings(self):
        self._apply_flags()
        self.apply_size()
        self._timer.setInterval(int(1000 / max(5, self.settings.get("appearance.fps", 30))))
        self.update()

    def restore_position(self):
        pos = self.settings.get("appearance.position")
        screens = QGuiApplication.screens()
        target = None
        if isinstance(pos, (list, tuple)) and len(pos) == 2:
            pt = QPoint(int(pos[0]), int(pos[1]))
            for sc in screens:
                if sc.availableGeometry().intersects(self.frameGeometry().translated(pt - self.pos())):
                    target = pt
                    break
        if target is None and screens:
            g = screens[0].availableGeometry()
            target = QPoint(g.right() - self.width() - 40, g.bottom() - self.height() - 40)
        if target is not None:
            self.move(target)

    def save_position(self):
        self.settings.set("appearance.position", [self.x(), self.y()])

    # ---- frame loop -------------------------------------------------------------
    def _frame(self):
        now = time.monotonic()
        dt = min(now - self._last, 0.1)
        self._last = now
        speed = float(self.settings.get("appearance.animation_speed", 1.0))
        sdt = dt * speed
        self.expressions.update(sdt)
        cur = self.expressions.current
        self.animation.blink_scale = 2.5 if cur in ("sleepy", "exhausted", "relaxed") else 1.0
        self.animation.tick(sdt, can_blink=self.expressions.params["eye_open"] > 0.25)
        # cursor direction
        c = QCursor.pos()
        ctr = self.mapToGlobal(self.rect().center())
        reach = 420.0 * float(self.settings.get("appearance.size", 1.0))
        self.animation.set_cursor((c.x() - ctr.x()) / reach, (c.y() - ctr.y()) / reach)
        # smooth drag follow
        if self._drag_target is not None:
            cur_pos = self.pos()
            nx = cur_pos.x() + (self._drag_target.x() - cur_pos.x()) * 0.35
            ny = cur_pos.y() + (self._drag_target.y() - cur_pos.y()) * 0.35
            new = QPoint(round(nx), round(ny))
            vx = new.x() - cur_pos.x()
            self.lean += (max(-14, min(14, vx * 0.8)) - self.lean) * 0.25
            if new != cur_pos:
                self.move(new)
                self.moved.emit()
        else:
            self.lean *= 0.85
        for g in self.detector.tick():
            self._emit(g)
        self._clock_t += sdt
        self.fps_actual = 0.9 * self.fps_actual + 0.1 * (1 / dt) if dt > 0 else self.fps_actual
        self.update()

    def set_listening(self, on):
        self.listening = on
        self.update()

    # ---- painting -------------------------------------------------------------------
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform | QPainter.TextAntialiasing)
        p.fillRect(self.rect(), QColor(0, 0, 0, 1))      # keeps transparent pixels clickable
        p.setOpacity(float(self.settings.get("appearance.opacity", 1.0)))
        p.scale(self.width() / LW, self.height() / LH)
        st = self.animation.compose(self.expressions.params)
        st["lean"] = self.lean
        self.style.glow = float(self.settings.get("appearance.glow", 1.0))
        render_face(p, st, self.style, self._clock_t, self.listening)
        p.end()

    # ---- mouse ----------------------------------------------------------------------------
    def _logical(self, pos):
        return pos.x() * LW / self.width(), pos.y() * LH / self.height()

    def _emit(self, g):
        self.gesture.emit(g)

    def mousePressEvent(self, e):
        region = region_at(*self._logical(e.position()))
        btn = "right" if e.button() == Qt.RightButton else "left"
        gp = e.globalPosition()
        if btn == "left":
            self._drag_off = e.globalPosition().toPoint() - self.pos()
        for g in self.detector.press((gp.x(), gp.y()), region, btn):
            self._emit(g)
            if g.name == "ptt_start":
                self.ptt.emit(True)
        e.accept()

    def mouseMoveEvent(self, e):
        gp = e.globalPosition()
        if e.buttons():
            for g in self.detector.move((gp.x(), gp.y())):
                self._emit(g)
                if g.name == "drag_start":
                    self._last_pos = self.pos()
            if self.detector._st and self.detector._st.get("mode") == "drag" and self._drag_off is not None:
                self._drag_target = gp.toPoint() - self._drag_off
        e.accept()

    def mouseReleaseEvent(self, e):
        gp = e.globalPosition()
        for g in self.detector.release((gp.x(), gp.y())):
            self._emit(g)
            if g.name == "ptt_end":
                self.ptt.emit(False)
            if g.name == "drop":
                self.save_position()
        self._drag_target = None
        self._drag_off = None
        e.accept()

    def enterEvent(self, e):
        self.hover.emit(True)

    def leaveEvent(self, e):
        self.hover.emit(False)

    def moveEvent(self, e):
        self.moved.emit()
        super().moveEvent(e)

    def closeEvent(self, e):
        self._timer.stop()
        super().closeEvent(e)
