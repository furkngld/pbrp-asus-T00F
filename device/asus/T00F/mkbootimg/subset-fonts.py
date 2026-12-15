#!/usr/bin/env python3
"""
Lossless glyph subsetting for the PBRP recovery fallback font (DroidSansFallback.ttf).

Why: the T00F OSIP recovery slot is 16,384,000 bytes and the stock fallback
font alone is ~3.6 MB of glyph outlines. ~49,000 of its glyphs can never be
shown by the recovery UI (all language XMLs combined use <=1,700 chars),
yet the file manager can still meet them in file names.

What this keeps (every kept glyph is copied verbatim, hinting included, so
rendered pixels are identical):
  1. Every character used by any gui/theme/common/languages/*.xml (UI strings)
  2. Filename-safety set:
     - GB2312 Level-1 hanzi (3,755 most frequent simplified Chinese)
     - Big5 standard hanzi block (common traditional Chinese)
     - Hiragana + katakana, bopomofo, hangul compatibility jamo
     - Latin-1 / Latin Extended-A / Extended-B, Greek, Cyrillic
     - Punctuation, currency (incl. U+20BA), letterlike, roman numerals,
       circled numbers, CJK symbols, fullwidth + halfwidth forms
  3. NotoSansCJKjp-Regular.ttf and RoboNoto-Medium.ttf are NOT touched: they
     already contain exactly the standard common Japanese/Korean sets, so
     Japanese/Korean file names keep 100% of their original coverage.

Usage: subset-fonts.py <theme_dir>
       (theme_dir = bootable/recovery/gui/theme inside the synced tree)
"""
import glob
import os
import re
import subprocess
import sys
import tempfile

from fontTools.ttLib import TTFont


def collect_ui_chars(languages_dir):
    """All distinct characters (plus &#NNNN; entities) used by UI language XMLs."""
    chars = {chr(c) for c in range(0x20, 0x7F)}
    for xml in sorted(glob.glob(os.path.join(languages_dir, "*.xml"))):
        with open(xml, encoding="utf-8", errors="ignore") as f:
            text = f.read()
        chars |= set(text)
        for ent in re.findall(r"&#(\d+);", text):
            try:
                chars.add(chr(int(ent)))
            except (ValueError, OverflowError):
                pass
    return chars


def gb2312_level1():
    """3,755 most frequent simplified hanzi, generated from the GB2312 codec."""
    out = set()
    for hi in range(0xB0, 0xD8):  # rows 16..55 = level 1
        for lo in range(0xA1, 0xFF):
            try:
                out.add(bytes([hi, lo]).decode("gb2312"))
            except UnicodeDecodeError:
                pass
    return out


def big5_common():
    """Standard Big5 hanzi block (common traditional Chinese), via codec."""
    out = set()
    for hi in range(0xA4, 0xC7):
        for lo in list(range(0x40, 0x7F)) + list(range(0xA1, 0xFF)):
            try:
                out.add(bytes([hi, lo]).decode("big5"))
            except UnicodeDecodeError:
                pass
    return out


def unicode_ranges():
    ranges = [
        (0x00A0, 0x024F),  # Latin-1, Latin Extended-A/B
        (0x0370, 0x04FF),  # Greek + Coptic, Cyrillic
        (0x2000, 0x206F),  # General punctuation
        (0x20A0, 0x20BF),  # Currency symbols (incl. U+20BA)
        (0x2100, 0x217F),  # Letterlike symbols + roman numerals
        (0x2460, 0x24FF),  # Circled numbers/letters
        (0x3000, 0x30FF),  # CJK symbols/punctuation + kana
        (0x3105, 0x312F),  # Bopomofo
        (0x3130, 0x318F),  # Hangul compatibility jamo
        (0xFF00, 0xFFEF),  # Fullwidth + halfwidth forms
    ]
    out = set()
    for lo, hi in ranges:
        out |= {chr(c) for c in range(lo, hi + 1)}
    return out


def main():
    theme_dir = sys.argv[1] if len(sys.argv) > 1 else "/opt/pbrp/bootable/recovery/gui/theme"
    languages_dir = os.path.join(theme_dir, "common", "languages")
    fonts_dir = os.path.join(theme_dir, "common", "fonts")
    target = os.path.join(fonts_dir, "DroidSansFallback.ttf")
    if not os.path.exists(target):
        sys.exit(f"subset-fonts: font not found: {target}")
    if not os.path.isdir(languages_dir):
        sys.exit(f"subset-fonts: languages dir not found: {languages_dir}")

    keep = collect_ui_chars(languages_dir) | gb2312_level1() | big5_common() | unicode_ranges()
    keep = {c for c in keep if not (0xD800 <= ord(c) <= 0xDFFF)}
    print(f"subset-fonts: keep set = {len(keep):,} candidate characters "
          "(UI + GB2312-L1 + Big5 + symbols/kana/Latin)")

    before = os.path.getsize(target)
    orig_cmap = set(TTFont(target).getBestCmap().keys())

    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        tf.write("".join(sorted(keep)))
        text_file = tf.name
    try:
        with tempfile.TemporaryDirectory(dir=fonts_dir) as tmpdir:
            out = os.path.join(tmpdir, "subset.ttf")
            subprocess.check_call([
                sys.executable, "-m", "fontTools.subset", target,
                f"--text-file={text_file}",
                f"--output-file={out}",
                "--layout-features=*",
                "--name-IDs=1,2,3,4,6",
                "--drop-tables+=DSIG",
                "--recalc-bounds",
            ])
            new_cmap = set(TTFont(out).getBestCmap().keys())
            lost = [c for c in sorted(keep) if ord(c) in orig_cmap and ord(c) not in new_cmap]
            if lost:
                sys.exit(f"subset-fonts: VERIFICATION FAILED - {len(lost)} promised characters "
                         f"lost, e.g. {[hex(ord(c)) for c in lost[:10]]}")
            after = os.path.getsize(out)
            if after >= before:
                sys.exit(f"subset-fonts: subset is not smaller ({after:,} >= {before:,}); aborting")
            han = sum(1 for c in new_cmap if 0x4E00 <= c <= 0x9FA5)
            os.replace(out, target)
    finally:
        os.unlink(text_file)

    print(f"subset-fonts: DroidSansFallback.ttf {before:,} -> {after:,} bytes "
          f"(-{(1 - after / before) * 100:.1f}%)")
    print(f"subset-fonts: kept {len(new_cmap):,} of {len(orig_cmap):,} original codepoints "
          f"({han:,} CJK unified ideographs)")
    print("subset-fonts: NotoSansCJKjp-Regular.ttf / RoboNoto-Medium.ttf left untouched "
          "(full standard jp/ko filename coverage)")


if __name__ == "__main__":
    main()
