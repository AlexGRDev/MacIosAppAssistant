#!/usr/bin/env python3
"""
Pure-Python LC_LOAD_WEAK_DYLIB injector for Mach-O ARM64.
Handles thin ARM64 and FAT (universal) binaries. No external tools needed.
"""
import struct

FAT_MAGIC          = 0xcafebabe
FAT_CIGAM          = 0xbebafeca
MH_MAGIC_64        = 0xfeedfacf
MH_CIGAM_64        = 0xcffaedfe
CPU_TYPE_ARM64     = 0x0100000c
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_SEGMENT_64      = 0x19


def _inject_slice(buf: bytearray, dylib_name: str) -> None:
    magic, = struct.unpack_from("<I", buf)
    if magic == MH_MAGIC_64:
        e = "<"
    elif magic == MH_CIGAM_64:
        e = ">"
    else:
        raise ValueError(f"Not a 64-bit Mach-O slice (magic={magic:#010x})")

    # Header fields: magic cputype cpusubtype filetype ncmds sizeofcmds flags reserved
    HDR = 32
    _, _, _, _, ncmds, sizeofcmds, _, _ = struct.unpack_from(f"{e}8I", buf, 0)

    # Scan load commands to find the minimum section file offset
    # (that's where the header padding ends and real data begins)
    data_start = len(buf)
    pos = HDR
    for _ in range(ncmds):
        cmd, cmdsize = struct.unpack_from(f"{e}II", buf, pos)
        if cmd == LC_SEGMENT_64:
            # segment64: 72-byte header, then nsects * 80-byte section64 structs
            nsects = struct.unpack_from(f"{e}I", buf, pos + 64)[0]
            for s in range(nsects):
                # section64 layout: sectname(16) segname(16) addr(8) size(8) offset(4)…
                file_off = struct.unpack_from(f"{e}I", buf, pos + 72 + s * 80 + 40)[0]
                if file_off > 0:
                    data_start = min(data_start, file_off)
        pos += max(cmdsize, 8)   # guard against corrupt cmdsize

    # Build the new load command
    name_bytes    = dylib_name.encode() + b"\x00"
    name_offset   = 24   # offset of name string from start of struct
    raw_size      = name_offset + len(name_bytes)
    cmdsize       = (raw_size + 7) & ~7      # 8-byte aligned

    cmd_buf  = struct.pack(f"{e}IIIIII",
                           LC_LOAD_WEAK_DYLIB, cmdsize,
                           name_offset, 0, 0x00010000, 0x00010000)
    cmd_buf += name_bytes
    cmd_buf  = cmd_buf + b"\x00" * (cmdsize - len(cmd_buf))

    # Verify there is enough padding between the last load command and first data
    free_start = HDR + sizeofcmds
    free_end   = data_start
    available  = free_end - free_start
    if available < len(cmd_buf):
        raise RuntimeError(
            f"No room for LC_LOAD_WEAK_DYLIB: {available} bytes free, "
            f"{len(cmd_buf)} needed. Use insert_dylib instead."
        )

    # Write the command and update the header
    buf[free_start : free_start + len(cmd_buf)] = cmd_buf
    struct.pack_into(f"{e}I", buf, 16, ncmds + 1)
    struct.pack_into(f"{e}I", buf, 20, sizeofcmds + len(cmd_buf))


def already_has(data: bytes, dylib_name: str) -> bool:
    return dylib_name.encode() in data


def inject(binary_path: str, dylib_name: str = "@rpath/FnMacBypass.dylib") -> bool:
    """
    Inject dylib_name into the binary at binary_path (in-place).
    Returns True if injected, False if already present.
    Raises RuntimeError if no space or not ARM64 Mach-O.
    """
    with open(binary_path, "rb") as f:
        raw = bytearray(f.read())

    if already_has(bytes(raw), dylib_name):
        return False   # already injected

    magic, = struct.unpack_from("<I", raw)

    if magic in (FAT_MAGIC, FAT_CIGAM):
        be   = (magic == FAT_MAGIC)
        e    = ">" if be else "<"
        _, nfat = struct.unpack_from(f"{e}II", raw, 0)
        found = False
        for i in range(nfat):
            cputype, _, offset, size, _ = struct.unpack_from(f"{e}IIIII", raw, 8 + i * 20)
            if cputype == CPU_TYPE_ARM64:
                sl = bytearray(raw[offset : offset + size])
                _inject_slice(sl, dylib_name)
                raw[offset : offset + size] = sl
                found = True
        if not found:
            raise RuntimeError("No ARM64 slice found in FAT binary.")
    else:
        _inject_slice(raw, dylib_name)

    with open(binary_path, "wb") as f:
        f.write(raw)
    return True
