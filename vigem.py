"""Minimal ctypes binding to ViGEmClient.dll for one virtual Xbox 360 controller."""

from ctypes import CDLL, Structure, c_short, c_ubyte, c_uint, c_ushort, c_void_p
from pathlib import Path

VIGEM_ERROR_NONE = 0x20000000
VIGEM_ERROR_BUS_NOT_FOUND = 0xE0000001

BUTTON_BITS = {
    "up": 0x0001,
    "down": 0x0002,
    "left": 0x0004,
    "right": 0x0008,
    "start": 0x0010,
    "back": 0x0020,
    "l3": 0x0040,
    "r3": 0x0080,
    "lb": 0x0100,
    "rb": 0x0200,
    "guide": 0x0400,
    "a": 0x1000,
    "b": 0x2000,
    "x": 0x4000,
    "y": 0x8000,
}


class XUSB_REPORT(Structure):
    _fields_ = [
        ("wButtons", c_ushort),
        ("bLeftTrigger", c_ubyte),
        ("bRightTrigger", c_ubyte),
        ("sThumbLX", c_short),
        ("sThumbLY", c_short),
        ("sThumbRX", c_short),
        ("sThumbRY", c_short),
    ]


class ViGEmError(Exception):
    pass


class BusNotFound(ViGEmError):
    pass


def check(code):
    if code == VIGEM_ERROR_BUS_NOT_FOUND:
        raise BusNotFound("ViGEmBus driver not found")
    if code != VIGEM_ERROR_NONE:
        raise ViGEmError(f"ViGEm error 0x{code:08X}")


def load_client():
    dll = CDLL(str(Path(__file__).parent / "vendor" / "ViGEmClient.dll"))
    signatures = {
        "vigem_alloc": (c_void_p, []),
        "vigem_free": (None, [c_void_p]),
        "vigem_connect": (c_uint, [c_void_p]),
        "vigem_disconnect": (None, [c_void_p]),
        "vigem_target_x360_alloc": (c_void_p, []),
        "vigem_target_free": (None, [c_void_p]),
        "vigem_target_add": (c_uint, [c_void_p, c_void_p]),
        "vigem_target_remove": (c_uint, [c_void_p, c_void_p]),
        "vigem_target_x360_update": (c_uint, [c_void_p, c_void_p, XUSB_REPORT]),
    }
    for name, (restype, argtypes) in signatures.items():
        function = getattr(dll, name)
        function.restype = restype
        function.argtypes = argtypes
    return dll


class Gamepad:
    """Plugs in on creation, unplugs on close()."""

    def __init__(self):
        self.dll = load_client()
        self.client = self.dll.vigem_alloc()
        try:
            check(self.dll.vigem_connect(self.client))
        except ViGEmError:
            self.dll.vigem_free(self.client)
            raise
        self.target = self.dll.vigem_target_x360_alloc()
        check(self.dll.vigem_target_add(self.client, self.target))
        # A new pad starts with its sticks about 10% off center, and the driver ignores
        # a neutral first report as "unchanged". Nudge one unit, then center.
        self.update(set(), (1 / 32767, 0), (0, 0))
        self.update(set(), (0, 0), (0, 0))

    def update(self, pressed, left, right):
        """pressed: set of control names. left/right: (x, y) in -1..1 with y pointing up."""
        report = XUSB_REPORT(
            sum(bit for name, bit in BUTTON_BITS.items() if name in pressed),
            255 if "lt" in pressed else 0,
            255 if "rt" in pressed else 0,
            *(round(axis * 32767) for axis in (*left, *right)),
        )
        check(self.dll.vigem_target_x360_update(self.client, self.target, report))

    def close(self):
        self.dll.vigem_target_remove(self.client, self.target)
        self.dll.vigem_target_free(self.target)
        self.dll.vigem_disconnect(self.client)
        self.dll.vigem_free(self.client)
