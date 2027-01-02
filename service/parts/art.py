# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Cover art and screenshots for RetroArch's playlists."""
import os, shutil, tempfile
import urllib.parse

from . import common, drives, emulators, firmware

THUMBS = os.path.join(common.RA, "thumbnails")
_THUMB_BAD = '&*/:`"<>?\\|'


def thumb_name(label):
    """RetroArch's thumbnail file name for a playlist label."""
    return "".join("_" if c in _THUMB_BAD else c for c in label)


def thumb_path(playlist, kind, label):
    return f"{playlist}/{kind}/{thumb_name(label)}.png"


IMAGE_MAX = 20 << 20   # bytes of a picture from RomM
PIXELS_MAX = 40 * 10 ** 6  # and its size once decoded: a TV has little memory
THUMB_HEIGHT = 512  # RetroArch scales thumbnails down anyway; keeps PNGs small


def jpeg_size(data):
    """(width, height) from a JPEG's frame header, or None."""
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            return None
        m = data[i + 1]
        if m == 0xFF:  # fill byte
            i += 1
            continue
        if m in (0x01, 0xD8) or 0xD0 <= m <= 0xD7:  # markers with no length
            i += 2
            continue
        seg = int.from_bytes(data[i + 2:i + 4], "big")
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h = int.from_bytes(data[i + 5:i + 7], "big")
            w = int.from_bytes(data[i + 7:i + 9], "big")
            return (w, h) if w and h else None
        i += 2 + seg
    return None


def png_bytes(rgb, w, h, stride):
    import zlib
    rows = b"".join(b"\x00" + rgb[y * stride:y * stride + w * 3] for y in range(h))

    def chunk(kind, body):
        return (len(body).to_bytes(4, "big") + kind + body
                + zlib.crc32(kind + body).to_bytes(4, "big"))
    ihdr = w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00"
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr)
            + chunk(b"IDAT", zlib.compress(rows, 6)) + chunk(b"IEND", b""))


def to_png(data):
    """PNG bytes for a PNG or JPEG image, or None.

    RetroArch on the TV only shows .png thumbnails and RomM serves JPEGs. The
    TV has GStreamer's JPEG decoder but no PNG encoder, so GStreamer decodes
    and scales to raw RGB and zlib writes the PNG. filesrc must hand over the
    whole file as one buffer: with no parser, avdec_mjpeg decodes only the
    first 4 KB block and the rest of the image comes out green."""
    import subprocess
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data
    if data[:3] != b"\xff\xd8\xff":
        return None
    size = jpeg_size(data)
    if not size:
        return None
    w0, h0 = size
    if w0 * h0 > PIXELS_MAX:
        return None
    h = min(h0, THUMB_HEIGHT)
    w = max(1, w0 * h // h0)
    work = tempfile.mkdtemp(prefix="art-", dir=common.BASE)
    src, raw = os.path.join(work, "in.jpg"), os.path.join(work, "out.rgb")
    try:
        with open(src, "wb") as f:
            f.write(data)
        subprocess.run(
            ["gst-launch-1.0", "-q", "filesrc", f"location={src}", f"blocksize={len(data)}", "!",
             f"image/jpeg,width={w0},height={h0},framerate=0/1", "!", "avdec_mjpeg", "!",
             "videoconvert", "!", "videoscale", "!",
             f"video/x-raw,format=RGB,width={w},height={h}", "!",
             "filesink", f"location={raw}"],
            check=True, timeout=60, stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        with open(raw, "rb") as f:
            rgb = f.read()
    except (OSError, subprocess.SubprocessError):
        return None
    finally:
        shutil.rmtree(work, ignore_errors=True)
    stride = (w * 3 + 3) & ~3  # GStreamer pads RGB rows to 4 bytes
    if len(rgb) != stride * h:
        return None
    return png_bytes(rgb, w, h, stride)


def sync_thumbnails(token, rom, slug):
    """Cover and first screenshot from RomM as RetroArch PNG thumbnails.

    Existing thumbnails are kept, and only the ones added here are deleted with
    the game (installs.remove_game). None are added where space is running out:
    inside the TV that's shared by all its apps, and a game plays without."""
    playlist = emulators.CORES.get(slug, (None,))[0]
    label = rom.get("name") or rom.get("fs_name")
    if not playlist or not label:
        return
    shots = rom.get("merged_screenshots") or []
    for kind, src in (("Named_Boxarts", rom.get("path_cover_large")),
                      ("Named_Snaps", shots[0] if shots else None)):
        if not src:
            continue
        rel = thumb_path(playlist, kind, label)
        dest = os.path.join(THUMBS, rel)
        if os.path.lexists(dest):
            continue
        if drives.space(THUMBS)["free"] < drives.TOOLS_HEADROOM:
            common.log(f"no artwork for {label}: space is running out where RetroArch keeps it")
            return
        path = urllib.parse.quote(src.split("?")[0])
        code, resp = common.api("GET", path, token=token, raw=True)
        if code != 200:
            print(f"  thumbnail {kind}: {code}")
            continue
        with resp:
            data = resp.read(IMAGE_MAX + 1)
        png = to_png(data) if len(data) <= IMAGE_MAX else None
        if not png:
            print(f"  thumbnail {kind}: couldn't convert to PNG")
            continue
        with common.as_retroarch():  # and RetroArch's own thumbnail updater can go on writing there
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with common.fresh(dest + ".part", "wb") as f:
                f.write(png)
            mark = common.mark(dest + ".part")
        firmware.note_added("art", rel, mark, dest)
        with common.as_retroarch():
            os.replace(dest + ".part", dest)
