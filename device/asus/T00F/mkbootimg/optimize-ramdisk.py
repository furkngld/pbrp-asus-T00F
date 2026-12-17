#!/usr/bin/env python3
"""
Lossless recovery ramdisk optimizer for ASUS Zenfone 5 (T00F) Intel OSIP slot.
Reads a mkbootfs-generated ramdisk (preserving exact Android fs_config modes/uids/gids),
applies strictly lossless optimizations (ELF strip, PNG level-0 IDAT for XZ,
exact-content newc hardlink dedup, type-grouped CPIO sorting, and optimal XZ BCJ/LZMA2),
and outputs the smallest valid Linux initramfs XZ stream.
"""
import concurrent.futures
import glob
import hashlib
import os
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import zlib
from collections import defaultdict


def decompress_input(path):
    with open(path, "rb") as f:
        magic = f.read(6)
    if magic[:6] == b"\xfd7zXZ\x00":
        return subprocess.check_output(["xz", "-dc", path])
    if magic[:2] == b"\x1f\x8b":
        return subprocess.check_output(["gzip", "-dc", path])
    if magic[:4] == b"\x04\x22\x4d\x18" or magic[:4] == b"\x02\x21\x4c\x18":
        return subprocess.check_output(["lz4", "-dc", path])
    if magic[:6] in (b"070701", b"070702"):
        with open(path, "rb") as f:
            return f.read()
    raise RuntimeError(f"Unknown ramdisk format magic={magic!r}")


def parse_newc_cpio(blob):
    entries = []
    pos = 0
    n = len(blob)
    # Track hardlinks (devmajor, devminor, ino) -> list of entry indices
    ino_groups = defaultdict(list)
    while pos + 110 <= n:
        magic = blob[pos : pos + 6]
        if magic not in (b"070701", b"070702"):
            # Skip zero padding between concatenated archives
            if blob[pos] == 0:
                pos += 1
                continue
            raise RuntimeError(f"Bad CPIO magic {magic!r} at offset {pos}")
        hdr = blob[pos : pos + 110].decode("ascii")
        fields = [int(hdr[6 + i * 8 : 14 + i * 8], 16) for i in range(13)]
        (
            ino,
            mode,
            uid,
            gid,
            nlink,
            mtime,
            filesize,
            devmajor,
            devminor,
            rdevmajor,
            rdevminor,
            namesize,
            _check,
        ) = fields
        pos += 110
        name = blob[pos : pos + namesize - 1].decode("utf-8", errors="surrogateescape")
        pos += namesize
        pos = (pos + 3) & ~3
        data = blob[pos : pos + filesize]
        pos += filesize
        pos = (pos + 3) & ~3
        if name == "TRAILER!!!":
            # Resolve hardlinks within this archive
            for grp in ino_groups.values():
                if len(grp) > 1:
                    payload = b""
                    for idx in grp:
                        if entries[idx]["data"]:
                            payload = entries[idx]["data"]
                    for idx in grp:
                        entries[idx]["data"] = payload
            ino_groups.clear()
            continue
        entry = {
            "mode": mode,
            "uid": uid,
            "gid": gid,
            "rdevmajor": rdevmajor,
            "rdevminor": rdevminor,
            "name": name,
            "data": data,
        }
        idx = len(entries)
        entries.append(entry)
        if stat.S_ISREG(mode) and nlink > 1:
            ino_groups[(devmajor, devminor, ino)].append(idx)
    return entries


def find_strip_tool():
    candidates = sorted(
        glob.glob("prebuilts/clang/host/linux-x86/*/bin/llvm-strip"), reverse=True
    )
    for c in candidates:
        if os.access(c, os.X_OK):
            return c
    for name in ("llvm-strip", "strip"):
        p = shutil.which(name)
        if p:
            return p
    return None


def strip_elf_bytes(data, strip_tool, is_shared, tmpdir):
    if not strip_tool or len(data) < 64 or not data.startswith(b"\x7fELF"):
        return data
    tmpf = os.path.join(tmpdir, "elf.bin")
    with open(tmpf, "wb") as f:
        f.write(data)
    flags = ["--strip-unneeded"] if is_shared else ["--strip-all"]
    flags.extend([
        "--remove-section=.gnu_debugdata",
        "--remove-section=.comment",
        "--remove-section=.note.gnu.gold-version",
    ])
    try:
        subprocess.run(
            [strip_tool] + flags + [tmpf],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=True,
        )
        with open(tmpf, "rb") as f:
            stripped = f.read()
        if stripped.startswith(b"\x7fELF") and len(stripped) < len(data):
            return stripped
    except Exception:
        pass
    finally:
        if os.path.exists(tmpf):
            os.unlink(tmpf)
    return data


KEEP_PNG_CHUNKS = {
    b"IHDR",
    b"PLTE",
    b"IDAT",
    b"IEND",
    b"tRNS",
    b"gAMA",
    b"cHRM",
    b"sRGB",
    b"iCCP",
    b"sBIT",
    b"bKGD",
    b"pHYs",
    b"acTL",
    b"fcTL",
    b"fdAT",
}


def png_to_level0(data):
    """Losslessly rewrite PNG IDAT using zlib level 0 so XZ LZMA2 compresses pixels directly."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        return data, False
    try:
        pos = 8
        n = len(data)
        idat = bytearray()
        chunks_before = []
        chunks_after = []
        seen_idat = False
        while pos + 12 <= n:
            length = struct.unpack(">I", data[pos : pos + 4])[0]
            ctype = data[pos + 4 : pos + 8]
            cdata = data[pos + 8 : pos + 8 + length]
            pos += 12 + length
            if ctype == b"IDAT":
                seen_idat = True
                idat.extend(cdata)
            elif ctype in KEEP_PNG_CHUNKS:
                if not seen_idat:
                    chunks_before.append((ctype, cdata))
                else:
                    chunks_after.append((ctype, cdata))
        if not idat:
            return data, False
        raw = zlib.decompress(bytes(idat))
        # Guard tmpfs RAM footprint and LZMA2 dictionary size for large images
        if len(raw) > 512 * 1024:
            return data, False
        c0 = zlib.compress(raw, 0)
        # Verify round-trip
        if zlib.decompress(c0) != raw:
            return data, False
        out = bytearray(b"\x89PNG\r\n\x1a\n")
        for ctype, cdata in chunks_before:
            crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
            out.extend(struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", crc))
        crc = zlib.crc32(b"IDAT" + c0) & 0xFFFFFFFF
        out.extend(struct.pack(">I", len(c0)) + b"IDAT" + c0 + struct.pack(">I", crc))
        for ctype, cdata in chunks_after:
            crc = zlib.crc32(ctype + cdata) & 0xFFFFFFFF
            out.extend(struct.pack(">I", len(cdata)) + ctype + cdata + struct.pack(">I", crc))
        return bytes(out), True
    except Exception:
        return data, False


def build_newc_cpio(entries, enable_hardlinks=True):
    out = bytearray()
    # Deduplicate identical regular files with same (mode, uid, gid) via newc hardlinks
    groups = defaultdict(list)
    if enable_hardlinks:
        for i, e in enumerate(entries):
            if stat.S_ISREG(e["mode"]) and len(e["data"]) > 0:
                h = hashlib.sha256(e["data"]).digest()
                groups[(e["mode"], e["uid"], e["gid"], h)].append(i)

    ino_map = {}
    next_ino = 1
    for i, e in enumerate(entries):
        if stat.S_ISREG(e["mode"]) and len(e["data"]) > 0 and enable_hardlinks:
            h = hashlib.sha256(e["data"]).digest()
            key = (e["mode"], e["uid"], e["gid"], h)
            grp = groups[key]
            if key not in ino_map:
                ino_map[key] = next_ino
                next_ino += 1
            ino = ino_map[key]
            nlink = len(grp)
            # Standard newc spec: write payload on the LAST hardlink entry
            payload = e["data"] if i == grp[-1] else b""
        else:
            ino = next_ino
            next_ino += 1
            nlink = 2 if stat.S_ISDIR(e["mode"]) else 1
            payload = e["data"]

        name_bytes = e["name"].encode("utf-8", errors="surrogateescape") + b"\x00"
        hdr = (
            f"070701"
            f"{ino:08x}"
            f"{e['mode']:08x}"
            f"{e['uid']:08x}"
            f"{e['gid']:08x}"
            f"{nlink:08x}"
            f"{0:08x}"
            f"{len(payload):08x}"
            f"{0:08x}"
            f"{0:08x}"
            f"{e['rdevmajor']:08x}"
            f"{e['rdevminor']:08x}"
            f"{len(name_bytes):08x}"
            f"{0:08x}"
        ).encode("ascii")
        out.extend(hdr)
        out.extend(name_bytes)
        if len(out) & 3:
            out.extend(b"\x00" * (4 - (len(out) & 3)))
        out.extend(payload)
        if len(out) & 3:
            out.extend(b"\x00" * (4 - (len(out) & 3)))

    # TRAILER!!!
    trailer = b"TRAILER!!!\x00"
    hdr = (
        f"070701"
        f"{0:08x}{0:08x}{0:08x}{0:08x}{1:08x}{0:08x}{0:08x}"
        f"{0:08x}{0:08x}{0:08x}{0:08x}{len(trailer):08x}{0:08x}"
    ).encode("ascii")
    out.extend(hdr)
    out.extend(trailer)
    if len(out) & 3:
        out.extend(b"\x00" * (4 - (len(out) & 3)))
    return bytes(out)


def classify_entry(e):
    mode = e["mode"]
    name = e["name"]
    if stat.S_ISDIR(mode):
        return (0, name.count("/"), name)
    if not stat.S_ISREG(mode):
        return (1, 0, name)
    data = e["data"]
    if data.startswith(b"\x7fELF"):
        ext = ".so" if ".so" in os.path.basename(name) else ".bin"
        return (2, ext, name)
    _, ext = os.path.splitext(name.lower())
    if ext == ".png":
        return (4, ext, name)
    if ext in (".xml", ".rc", ".prop", ".sh", ".py", ".txt", ".conf", ".cfg", ".json", ".fstab", ".flags"):
        return (3, ext, name)
    return (5, ext, name)


def xz_compress(data, bcj_x86=False, dict_mib=16):
    cmd = ["xz", "-T1", "--check=crc32"]
    if bcj_x86:
        cmd.append("--x86")
    cmd.extend([f"--lzma2=preset=9e,dict={dict_mib}MiB,nice=273,mf=bt4", "-c"])
    return subprocess.check_output(cmd, input=data)


def print_audit(entries):
    dir_sizes = defaultdict(int)
    files = []
    total = 0
    for e in entries:
        if stat.S_ISREG(e["mode"]):
            sz = len(e["data"])
            total += sz
            files.append((sz, e["name"]))
            parts = e["name"].strip("/").split("/")
            for depth in range(1, min(len(parts), 4)):
                dir_sizes["/".join(parts[:depth])] += sz
    print(f"=== Ramdisk Audit: {len(entries)} entries, {total:,} bytes uncompressed ===")
    print("--- Top 20 directories ---")
    for d, sz in sorted(dir_sizes.items(), key=lambda x: -x[1])[:20]:
        print(f"  {sz/1024/1024:7.2f} MiB  /{d}")
    print("--- Top 40 largest files ---")
    for sz, name in sorted(files, key=lambda x: -x[0])[:40]:
        print(f"  {sz/1024:8.1f} KiB  /{name}")


KEEP_TERMINFO = {
    "ansi",
    "dumb",
    "linux",
    "screen",
    "screen-256color",
    "vt100",
    "vt220",
    "xterm",
    "xterm-256color",
}


def should_drop_entry(name):
    norm = name.lstrip("./")
    if norm in ("ramdisk-files.txt", "ramdisk-files.sha256sum"):
        return True
    if norm.startswith("system/etc/terminfo/"):
        parts = norm.split("/")
        if len(parts) >= 5 and parts[-1] not in KEEP_TERMINFO:
            return True
    return False


def get_elf_needed(data, tmpdir=None):
    """Pure-Python ELF32/ELF64 DT_NEEDED parser (immune to Soong PATH sandbox)."""
    if len(data) < 64 or data[:4] != b"\x7fELF":
        return []
    ei_class = data[4]  # 1=32-bit, 2=64-bit
    ei_data = data[5]   # 1=LE, 2=BE
    end = "<" if ei_data == 1 else ">"
    if ei_class == 1:
        e_phoff, _ = struct.unpack_from(end + "II", data, 28)
        e_phentsize, e_phnum = struct.unpack_from(end + "HH", data, 42)
        ph_fmt = end + "IIIIIIII"
        dyn_fmt, dyn_sz = end + "iI", 8
    elif ei_class == 2:
        e_phoff, _ = struct.unpack_from(end + "QQ", data, 32)
        e_phentsize, e_phnum = struct.unpack_from(end + "HH", data, 54)
        ph_fmt = end + "IIQQQQQQ"
        dyn_fmt, dyn_sz = end + "qQ", 16
    else:
        return []

    loads = []
    dyn_off = dyn_sz_bytes = 0
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if off + struct.calcsize(ph_fmt) > len(data):
            break
        fields = struct.unpack_from(ph_fmt, data, off)
        if ei_class == 1:
            p_type, p_offset, p_vaddr, _, p_filesz, _, _, _ = fields
        else:
            p_type, _, p_offset, p_vaddr, _, p_filesz, _, _ = fields
        if p_type == 1:  # PT_LOAD
            loads.append((p_vaddr, p_offset, p_filesz))
        elif p_type == 2:  # PT_DYNAMIC
            dyn_off, dyn_sz_bytes = p_offset, p_filesz

    if not dyn_off or not dyn_sz_bytes:
        return []

    def vaddr_to_off(va):
        for pv, po, pf in loads:
            if pv <= va < pv + pf:
                return po + (va - pv)
        return None

    needed_offsets = []
    strtab_va = None
    for off in range(dyn_off, min(dyn_off + dyn_sz_bytes, len(data) - dyn_sz + 1), dyn_sz):
        d_tag, d_val = struct.unpack_from(dyn_fmt, data, off)
        if d_tag == 0:
            break
        elif d_tag == 1:  # DT_NEEDED
            needed_offsets.append(d_val)
        elif d_tag == 5:  # DT_STRTAB
            strtab_va = d_val

    if strtab_va is None:
        return []
    strtab_off = vaddr_to_off(strtab_va)
    if strtab_off is None:
        return []
    res = []
    for noff in needed_offsets:
        s = strtab_off + noff
        if s >= len(data):
            continue
        e = data.find(b"\x00", s)
        if e != -1:
            res.append(data[s:e].decode("utf-8", "replace"))
    return res


def inject_missing_needed_libs(entries, syslib_dir, tmpdir):
    """Transitively inject any DT_NEEDED .so missing from recovery ramdisk."""
    present = {
        os.path.basename(e["name"])
        for e in entries
        if ".so" in os.path.basename(e["name"])
    }
    injected = []
    queue = [
        e["data"]
        for e in entries
        if stat.S_ISREG(e["mode"])
        and e["data"].startswith(b"\x7fELF")
        and e["name"].lstrip("./") in (
            "system/bin/init",
            "system/bin/recovery",
            "system/bin/adbd",
            "system/bin/sh",
            "system/bin/linker",
        )
    ]
    checked_libs = set()
    # Map existing libs so we can follow transitive dependencies of already-present libs too
    lib_data_map = {
        os.path.basename(e["name"]): e["data"]
        for e in entries
        if stat.S_ISREG(e["mode"]) and e["data"].startswith(b"\x7fELF") and ".so" in os.path.basename(e["name"])
    }
    while queue:
        blob = queue.pop(0)
        for dep in get_elf_needed(blob, tmpdir):
            if dep in checked_libs:
                continue
            checked_libs.add(dep)
            if dep in present:
                if dep in lib_data_map:
                    queue.append(lib_data_map[dep])
                continue
            src = os.path.join(syslib_dir, dep) if syslib_dir else ""
            if src and os.path.isfile(src):
                with open(src, "rb") as f:
                    dep_data = f.read()
                entries.append({
                    "ino": 0,
                    "mode": stat.S_IFREG | 0o644,
                    "uid": 0,
                    "gid": 0,
                    "nlink": 1,
                    "mtime": 0,
                    "devmajor": 0,
                    "devminor": 0,
                    "rdevmajor": 0,
                    "rdevminor": 0,
                    "name": f"system/lib/{dep}",
                    "data": dep_data,
                })
                present.add(dep)
                lib_data_map[dep] = dep_data
                injected.append((dep, len(dep_data)))
                queue.append(dep_data)
            else:
                raise RuntimeError(f"CRITICAL: missing required shared library '{dep}' (searched: {syslib_dir})")
    if injected:
        print(f"=== Injected {len(injected)} missing NEEDED shared libraries into system/lib/ ===")
        for dep, sz in injected:
            print(f"  + system/lib/{dep} ({sz:,} B)")
    else:
        print("=== Verified: all core recovery binaries have 0 missing NEEDED shared libraries ===")


def main():
    if len(sys.argv) not in (3, 4):
        print(f"Usage: {sys.argv[0]} <input_ramdisk> <output_ramdisk_xz> [syslib_dir]", file=sys.stderr)
        sys.exit(1)
    in_path, out_path = sys.argv[1], sys.argv[2]
    syslib_dir = sys.argv[3] if len(sys.argv) == 4 else None
    orig_size = os.path.getsize(in_path)
    raw_cpio = decompress_input(in_path)
    raw_entries = parse_newc_cpio(raw_cpio)
    entries = [e for e in raw_entries if not should_drop_entry(e["name"])]
    dropped = len(raw_entries) - len(entries)
    dropped_bytes = sum(len(e["data"]) for e in raw_entries if should_drop_entry(e["name"]))
    print(f"=== Pruned {dropped} non-runtime/unused-terminfo entries ({dropped_bytes:,} B uncompressed) ===")
    print_audit(entries)

    # 1. Inject any missing transitive NEEDED libs, then strip ELFs losslessly
    strip_tool = find_strip_tool()
    elf_saved = 0
    elf_count = 0
    png_count = 0
    png_raw_delta = 0
    png_orig_map = {}
    with tempfile.TemporaryDirectory(dir=os.path.dirname(os.path.abspath(out_path))) as tmpdir:
        inject_missing_needed_libs(entries, syslib_dir, tmpdir)
        for e in entries:
            if not stat.S_ISREG(e["mode"]) or not e["data"]:
                continue
            if e["data"].startswith(b"\x7fELF"):
                elf_count += 1
                is_so = ".so" in os.path.basename(e["name"])
                new_data = strip_elf_bytes(e["data"], strip_tool, is_so, tmpdir)
                elf_saved += len(e["data"]) - len(new_data)
                e["data"] = new_data
            elif e["name"].lower().endswith(".png"):
                new_data, ok = png_to_level0(e["data"])
                if ok:
                    png_orig_map[e["name"]] = e["data"]
                    png_count += 1
                    png_raw_delta += len(new_data) - len(e["data"])
                    e["data"] = new_data

    print(
        f"=== Optimization: strip_tool={strip_tool}, ELFs={elf_count} (saved {elf_saved:,} B), "
        f"PNGs_level0={png_count} (uncompressed delta {png_raw_delta:+,} B) ==="
    )

    # Count dedup savings
    seen = {}
    dup_bytes = 0
    dup_files = 0
    for e in entries:
        if stat.S_ISREG(e["mode"]) and e["data"]:
            key = (e["mode"], e["uid"], e["gid"], hashlib.sha256(e["data"]).digest())
            if key in seen:
                dup_files += 1
                dup_bytes += len(e["data"])
            else:
                seen[key] = e["name"]
    print(f"=== Exact duplicates hardlinked: {dup_files} files ({dup_bytes:,} B) ===")

    # Sort entries by type
    sorted_entries = sorted(entries, key=classify_entry)

    # Build single-stream CPIO payload (always single XZ stream for maximum 3.10 initramfs reliability)
    cpio_all = build_newc_cpio(sorted_entries, enable_hardlinks=True)

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
        f_solid = ex.submit(xz_compress, cpio_all, False, 16)
        f_bcj = ex.submit(xz_compress, cpio_all, True, 16)
        xz_solid = f_solid.result()
        xz_bcj = f_bcj.result()

    candidates = [
        ("solid-lzma2-16M", xz_solid),
        ("solid-x86-bcj-16M", xz_bcj),
    ]
    if min(len(b) for _, b in candidates) > 12_950_000:
        candidates.append(("solid-x86-bcj-32M", xz_compress(cpio_all, True, 32)))

    for label, blob in candidates:
        print(f"  Strategy {label:25s}: {len(blob):10,} bytes (vs orig {orig_size:,}: {len(blob)-orig_size:+,} B)")

    best_label, best_blob = min(candidates, key=lambda x: len(x[1]))
    print(f"=== Selected best strategy: {best_label} ({len(best_blob):,} bytes) ===")
    with open(out_path, "wb") as f:
        f.write(best_blob)


if __name__ == "__main__":
    main()
