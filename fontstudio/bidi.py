"""Use local ICU's Unicode bidi algorithm to itemize a proof line for HarfBuzz."""

import ctypes as C
import ctypes.util
from functools import lru_cache
import re
import sys
import unicodedata

I32 = C.c_int32
U16 = C.c_uint16


@lru_cache(maxsize=1)
def _icu():
    if sys.platform == "win32":
        try:
            lib = C.CDLL("icu.dll", winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32
        except OSError:
            return None
        library = "icu.dll"
    else:
        library = ctypes.util.find_library("icucore" if sys.platform == "darwin" else "icuuc")
        if not library:
            return None
        try:
            lib = C.CDLL(library)
        except OSError:
            return None
    version = re.search(r"(?:\.so\.|\.)(\d+)(?:\.|$)", library)
    suffix = "_" + version[1] if version and not hasattr(lib, "ubidi_open") else ""
    signatures = {
        "ubidi_open": (C.c_void_p, []),
        "ubidi_close": (None, [C.c_void_p]),
        "ubidi_setPara": (None, [C.c_void_p, C.POINTER(U16), I32, C.c_uint8, C.c_void_p, C.POINTER(I32)]),
        "ubidi_countRuns": (I32, [C.c_void_p, C.POINTER(I32)]),
        "ubidi_getLevelAt": (C.c_uint8, [C.c_void_p, I32]),
        "ubidi_getVisualRun": (C.c_int, [C.c_void_p, I32, C.POINTER(I32), C.POINTER(I32)]),
        "u_getVersion": (None, [C.POINTER(C.c_uint8)]),
    }
    api = {}
    for name, (result, args) in signatures.items():
        f = getattr(lib, name + suffix, None)
        if f is None:
            return None
        f.restype, f.argtypes = result, args
        api[name] = f
    return api


@lru_cache(maxsize=1)
def engine_identity():
    api = _icu()
    if not api:
        return "single-direction-only"
    version = (C.c_uint8 * 4)()
    api["u_getVersion"](version)
    return "icu-" + ".".join(map(str, version))


def _level_runs(text):
    """Return (engine, visual runs with logical codepoint offsets) for a single line."""
    api = _icu()
    if not text:
        return engine_identity(), []
    if not api:
        classes = {unicodedata.bidirectional(ch) for ch in text}
        if classes <= {"R", "AL", "NSM", "WS"}:
            direction = "rtl"
        elif classes <= {"L", "EN", "NSM", "WS"}:
            direction = "ltr"
        else:
            return "browser-required", []
        return "single-direction-only", [(0, len(text), direction, int(direction == "rtl"))]

    # UBiDi receives native-endian UTF-16 units. HarfBuzz clusters in this studio
    # are Python string indexes, including when supplementary characters occur.
    raw = text.encode("utf-16-le" if sys.byteorder == "little" else "utf-16-be")
    count = len(raw) // 2
    buf = (U16 * count).from_buffer_copy(raw)
    boundaries = {0: 0}
    units = 0
    for index, ch in enumerate(text, 1):
        units += 2 if ord(ch) > 0xFFFF else 1
        boundaries[units] = index
    bidi = api["ubidi_open"]()
    if not bidi:
        raise MemoryError("ICU_BIDI_ALLOCATION")
    try:
        status = I32()
        # First-strong paragraph direction with LTR fallback, as HTML dir=auto.
        api["ubidi_setPara"](bidi, buf, count, 0xFE, None, C.byref(status))
        if status.value > 0:
            raise ValueError("ICU_BIDI_PARAGRAPH")
        n = api["ubidi_countRuns"](bidi, C.byref(status))
        if status.value > 0:
            raise ValueError("ICU_BIDI_RUNS")
        runs = []
        for i in range(n):
            start, length = I32(), I32()
            rtl = api["ubidi_getVisualRun"](bidi, i, C.byref(start), C.byref(length))
            level = api["ubidi_getLevelAt"](bidi, start.value)
            runs.append((boundaries[start.value], boundaries[start.value + length.value],
                         "rtl" if rtl else "ltr", level))
        return engine_identity(), runs
    finally:
        api["ubidi_close"](bidi)

def visual_runs(text):
    """Directional runs in visual order, with logical Python string offsets."""
    engine, runs = _level_runs(text)
    return engine, [(start, end, direction) for start, end, direction, level in runs]


def itemize(text):
    """Subdivide directional runs by script without splitting combining sequences."""
    from fontTools.unicodedata import script

    engine, runs = _level_runs(text)
    items = []
    for start, end, direction, level in runs:
        scripts = [script(ch) for ch in text[start:end]]
        strong = next((s for s in scripts if s not in {"Zyyy", "Zinh", "Zzzz"}), "Zyyy")
        groups = []
        for i, value in enumerate(scripts, start):
            if value not in {"Zyyy", "Zinh", "Zzzz"}:
                strong = value
            if groups and groups[-1]["script"] == strong:
                groups[-1]["end"] = i + 1
            else:
                groups.append(dict(start=i, end=i+1, direction=direction, level=level, script=strong))
        items.extend(reversed(groups) if direction == "rtl" else groups)
    logical_index = {r["start"]: i for i, r in enumerate(sorted(items, key=lambda x:x["start"]))}
    for i, run in enumerate(items):
        run["logical_index"] = logical_index[run["start"]]
        run["visual_index"] = i
    return engine, items
