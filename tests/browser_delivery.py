"""Exercise the actual WOFF2 gate with matched, mismatched and damaged local files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from fontstudio.build import compile_family
from fontstudio.drawing import coverage
from fontstudio.toolcheck import check_file
from tests.browser_fixture import browser_drawing
from tests.studio_fixture import brief


def controls():
    c = brief(weights=(400, 700))
    files, _ = compile_family({str(w): browser_drawing(c, full=True, w=w) for w in c["weights"]}, c)
    raw = files["Font-400.woff2"]
    report = {}
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "Font-400.woff2"
        for label, data, reference, expected in [
            ("matched", raw, files["Font-400.ttf"], "pass"),
            ("other_weight", raw, files["Font-700.ttf"], "fail"),
            ("damaged_container", raw[:16], files["Font-400.ttf"], "fail"),
        ]:
            path.write_bytes(data)
            row = check_file("webfont", data, path, c["sizes"], coverage(c), words=c["words"], companion=reference)
            report[label] = row["status"]
            if row["status"] != expected:
                raise RuntimeError(f"{label}: {row['status']} {row.get('detail', '')}")
    return report


if __name__ == "__main__":
    print(json.dumps(controls()))
