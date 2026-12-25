"""Rebuild web/public/fonts from the official Archivo variable font.

Run: uv run --no-project --with fonttools==4.61.1 --with brotli python scripts/build_fonts.py <Archivo.ttf> web/public/fonts
"""

import sys
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont

# Latin covers the interface. Latin Extended loads only when a page needs it.
# Keep these in step with unicode-range in web/src/styles/base.css.
RANGES = {
    "archivo-latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,"
    "U+2190-2193,U+2212,U+2215,U+2260,U+2264-2265,U+FEFF,U+FFFD",
    "archivo-latin-ext": "U+0100-0130,U+0132-0151,U+0154-02BA,U+02BD-02C5,U+02C7-02CC,U+02CE-02D7,U+02DD-02FF,"
    "U+1E00-1E9F,U+1EF2-1EFF,U+20A0-20AB,U+20AD-20C0",
}


def main() -> None:
    source, out = sys.argv[1], Path(sys.argv[2])
    for name, ranges in RANGES.items():
        font = TTFont(source)
        options = subset.Options()
        options.layout_features = ["*"]
        subsetter = subset.Subsetter(options)
        subsetter.populate(unicodes=subset.parse_unicodes(ranges))
        subsetter.subset(font)
        font.flavor = "woff2"
        path = out / f"{name}.woff2"
        font.save(path)
        made = TTFont(path)
        axes = {axis.axisTag: (axis.minValue, axis.defaultValue, axis.maxValue) for axis in made["fvar"].axes}
        features = {record.FeatureTag for record in made["GSUB"].table.FeatureList.FeatureRecord}
        minus = 0x2212 in made.getBestCmap()
        # Only the main file holds digits, so only it needs tabular figures.
        if (name == "archivo-latin" and "tnum" not in features) or not {"wght", "wdth"} <= set(axes):
            raise SystemExit(f"{name}: tabular figures or a needed axis are missing")
        print(
            name,
            f"{path.stat().st_size // 1024} KB",
            axes,
            f"tabular figures {'tnum' in features}, minus sign {minus}",
        )


if __name__ == "__main__":
    main()
