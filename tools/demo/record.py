#!/usr/bin/env python3
# Copyright (C) 2026 Parlorcade contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Records a virtual LG TV (a Beanjar VM) as 30 frames a second of video, for
tour.py. Needs Linux, Beanjar 0.9 and ffmpeg.

  record.py VM SECONDS OUT.mkv     (SIZE=1280x720 HELPERS=4)

One of Beanjar's viewers can't hand over pictures fast enough, so several of
them, without a window, take turns.
"""
import glob, os, shutil, socket, struct, subprocess, sys, tempfile, threading, time

HEADER = struct.Struct("<6Iii")  # magic, number, mode, width, height, bytes that follow, x, y
MAGIC, BLENDED = 0x50414357, 3   # mode 3: video, games and apps in one picture
WIDTH, HEIGHT = (int(x) for x in os.environ.get("SIZE", "1280x720").split("x"))
HELPERS, FPS = int(os.environ.get("HELPERS", 4)), 30
SLACK = 0.7  # seconds a picture may be late


def vm_bus(vm):
    run = os.path.realpath(os.path.expanduser(f"~/.local/share/beanjar/vms/{vm}/run"))
    for p in glob.glob(f"/run/user/{os.getuid()}/beanjar/*/run"):
        if os.path.realpath(p) == run:
            return os.path.join(os.path.dirname(p), "dbus.sock")
    sys.exit(f"{vm} isn't running")


def read(conn, size):
    data = bytearray(size)
    view, at = memoryview(data), 0
    while at < size:
        n = conn.recv_into(view[at:])
        if not n:
            raise EOFError
        at += n
    return data


def picture(conn, number):
    """One RGBA picture, or None if the viewer has none yet."""
    conn.sendall(HEADER.pack(MAGIC, number, BLENDED, WIDTH, HEIGHT, 0, 0, 0))
    size = HEADER.unpack(read(conn, HEADER.size))[5]
    return read(conn, size) if size else None


def helper(folder, bus, viewers):
    """Start a viewer of our own; it connects to the capture.sock beside its bus."""
    os.mkdir(folder)
    os.symlink(bus, folder + "/dbus.sock")
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(folder + "/capture.sock")
        listener.listen(1)
        listener.settimeout(15)
        viewers.append(subprocess.Popen(["/usr/bin/beanjar-viewer", f"unix:path={folder}/dbus.sock", "--headless", "--capture-sink"],
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        conn = listener.accept()[0]
    conn.settimeout(5)
    read(conn, HEADER.size)  # its greeting
    for number in range(1, 200):
        if picture(conn, number):
            return conn
        time.sleep(.05)
    sys.exit("no picture from the TV")


def record(conns, seconds, out):
    pictures, lock, stop, turn = {}, threading.Lock(), threading.Event(), [0]
    encoder = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{WIDTH}x{HEIGHT}", "-r", str(FPS), "-i", "-",
                                "-pix_fmt", "yuv420p", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "8", "-threads", "3", out], stdin=subprocess.PIPE)
    start = time.time() + .1
    print(f"start {start:.3f}", flush=True)

    def take_turns(conn):
        number = 1000
        while not stop.is_set():
            with lock:  # the next frame nobody is getting
                frame = turn[0] = max(turn[0] + 1, int((time.time() - start) * FPS) + 1)
            time.sleep(max(0, start + frame / FPS - time.time()))
            number += 1
            try:
                got = picture(conn, number)
            except (OSError, EOFError):
                return  # the end; if it's too early, the count below shows it
            if got:
                with lock:
                    pictures[frame] = got

    threads = [threading.Thread(target=take_turns, args=(c,), daemon=True) for c in conns]
    for t in threads:
        t.start()
    last, new, frames = None, 0, int(seconds * FPS)
    for frame in range(1, frames + 1):
        time.sleep(max(0, start + frame / FPS + SLACK - time.time()))
        with lock:
            got = pictures.pop(frame, None)
        new += got is not None
        last = got or last
        if last:
            encoder.stdin.write(last)
    stop.set()
    encoder.stdin.close()
    encoder.wait()
    for t in threads:
        t.join(3)
    print(f"{new} new pictures of {frames}")


def main(vm, seconds, out):
    bus, viewers, top = vm_bus(vm), [], tempfile.mkdtemp(prefix="record-")
    try:
        record([helper(f"{top}/{i}", bus, viewers) for i in range(HELPERS)], float(seconds), out)
    finally:
        for v in viewers:
            v.terminate()
        for v in viewers:
            v.wait()
        shutil.rmtree(top)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
