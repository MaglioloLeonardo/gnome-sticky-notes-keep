"""Move and resize notes in client coordinates, without a window-manager grab.

Qt's normal mouse events do not identify which X11 master pointer moved.
Preserve that identity for our two drag handles before Qt merges the streams.
Text editing, menus, scroll wheels and all other windows keep Qt's default path.
"""

import ctypes
import os
import struct
from dataclasses import dataclass

from PyQt5 import QtCore as C
from PyQt5 import QtWidgets as W
from PyQt5.QtCore import Qt

MOUSE = -1  # Qt fallback, distinct from all XInput2 device IDs
PRESS, RELEASE, MOTION, HIERARCHY = 4, 5, 6, 11


@dataclass
class Gesture:
    note: W.QWidget
    resize: bool
    origin: C.QPointF
    geometry: C.QRect
    scale: float


def xinput_opcode():
    """Look up the server-assigned XInput opcode once. No global input selection."""
    if (
        W.QApplication.platformName() != "xcb"
        or os.getenv("QT_XCB_NO_XI2_MOUSE")
        or os.getenv("QT_XCB_NO_XI2")
    ):
        return None
    try:
        x = ctypes.CDLL("libX11.so.6")
        ptr = ctypes.c_void_p
        output = ctypes.POINTER(ctypes.c_int)
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]
        x.XOpenDisplay.restype = ptr
        x.XCloseDisplay.argtypes = [ptr]
        x.XQueryExtension.argtypes = [ptr, ctypes.c_char_p, output, output, output]
        display = x.XOpenDisplay(None)
        if display:
            try:
                opcode, first, error = ctypes.c_int(), ctypes.c_int(), ctypes.c_int()
                if x.XQueryExtension(
                    display,
                    b"XInputExtension",
                    ctypes.byref(opcode),
                    ctypes.byref(first),
                    ctypes.byref(error),
                ):
                    return opcode.value
            finally:
                x.XCloseDisplay(display)
    except (OSError, AttributeError):
        pass
    return None


class Drags(C.QAbstractNativeEventFilter):
    def __init__(self, app):
        super().__init__()
        self.active = {}
        self.opcode = xinput_opcode()
        if self.opcode:
            app.installNativeEventFilter(self)

    def start(self, device, note, local, root, scale=1.0):
        self.end(device)
        area = note.grip(local)
        if area is None:
            return False
        # Simultaneous gestures on different notes are independent. If two
        # people take the same handle the first one keeps it until release.
        if self.owns(note):
            return True
        self.active[device] = Gesture(
            note, area == "resize", C.QPointF(root), note.geometry(), scale
        )
        note.fit_timer.stop()
        note.editor.clearFocus()
        note.editing(False)
        note.raise_()
        note.setCursor(Qt.SizeFDiagCursor if area == "resize" else Qt.ClosedHandCursor)
        return True

    def owns(self, note):
        return any(g.note is note for g in self.active.values())

    def update(self, device, root):
        gesture = self.active.get(device)
        if not gesture:
            return False
        note = gesture.note
        # Use the absolute root coordinates carried by THIS event. The system
        # cursor can be on a different monitor, or belong to another seat.
        delta = ((C.QPointF(root) - gesture.origin) / gesture.scale).toPoint()
        rect = gesture.geometry
        if gesture.resize:
            target = (rect.size() + C.QSize(delta.x(), delta.y())).expandedTo(note.minimumSize())
            if target != note.size():
                note.n["manual_height"] = True
                note.n["expanded_h"] = target.height()
                note.resize(target)
        else:
            note.move(rect.topLeft() + delta)
        return True

    def end(self, device, root=None):
        if root is not None:
            # Release includes the final position, even for coalesced motion.
            self.update(device, root)
        gesture = self.active.pop(device, None)
        if gesture is None:
            return False
        note = gesture.note
        note.unsetCursor()
        if note.isVisible():
            note.clamp()
            note.queue_fit()
        note.m.changed()
        return True

    def forget(self, note):
        for device, g in list(self.active.items()):
            if g.note is note:
                self.end(device)

    def nativeEventFilter(self, event_type, message):
        if event_type != b"xcb_generic_event_t" or not message:
            return False, 0
        # XCB stores an extra full_sequence word immediately after the first
        # 32 bytes. Only access the fixed prefix and any declared mask byte.
        address = int(message)
        head = ctypes.string_at(address, 32)
        kind, opcode, words, event, device = struct.unpack_from("=BB2xIHH", head)
        if kind != 35 or opcode != self.opcode:
            return False, 0
        if event == HIERARCHY and self.active:
            count = struct.unpack_from("=H", head, 20)[0]
            if count <= min(words // 3, 1024):
                infos = ctypes.string_at(address + 36, count * 12)
                for ident, flags in struct.iter_unpack("=H6xI", infos):
                    if flags & (2 | 128):  # XIMasterRemoved or XIDeviceDisabled
                        self.end(ident)
            return False, 0
        if event not in (PRESS, RELEASE, MOTION) or words < 12:
            return False, 0
        if event != PRESS and device not in self.active:
            return False, 0
        button, window = struct.unpack_from("=I4xI", head, 16)
        if event != MOTION and button != 1:
            return False, 0
        x, y, local_x, local_y, mask_words = struct.unpack(
            "=iiiiH", ctypes.string_at(address + 36, 18)
        )
        root = C.QPointF(x / 65536, y / 65536)
        if event == PRESS:
            if W.QApplication.activePopupWidget() or W.QApplication.activeModalWidget():
                return False, 0
            note = W.QWidget.find(window)
            if note is None or getattr(note, "drags", None) is not self or not note.isVisible():
                return False, 0
            scale = note.devicePixelRatioF()
            local = C.QPointF(local_x / 65536 / scale, local_y / 65536 / scale)
            return self.start(device, note, local, root, scale), 0
        if event == RELEASE:
            return self.end(device, root), 0
        if mask_words and words >= 13 and not (ctypes.c_ubyte.from_address(address + 84).value & 2):
            # A release was lost. Never drag a note on mere hover.
            self.end(device)
            return False, 0
        return self.update(device, root), 0
