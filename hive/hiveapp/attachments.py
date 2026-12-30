"""Bounded screenshot decoding and container checks for short video attachments."""
import struct
import zlib

from .models import Attachment, Activity
from .work import WorkError, task_stage

SIGNATURE = b"\x89PNG\r\n\x1a\n"
LIMIT = 5 * 1024 * 1024


def checked_png(upload):
    if upload.size > LIMIT:
        raise WorkError("This image is too large. Choose a smaller screenshot.")
    raw = upload.read()
    invalid = WorkError("Choose a valid PNG, JPEG or WebP screenshot.")
    if not raw.startswith(SIGNATURE):
        raise invalid
    pos = 8
    compressed = bytearray()
    header = None
    # Keep only the pixels. Never serve arbitrary original uploads or metadata.
    while pos + 12 <= len(raw):
        length, kind = struct.unpack_from(">I4s", raw, pos)
        end = pos + 8 + length
        if end + 4 > len(raw) or zlib.crc32(raw[pos+4:end]) != struct.unpack_from(">I", raw, end)[0]:
            raise invalid
        data = raw[pos+8:end]
        pos = end + 4
        if header is None:
            if kind != b"IHDR" or length != 13:
                raise invalid
            width, height, depth, typ, enc, flt, interlace = struct.unpack(">IIBBBBB", data)
            if not (1 <= width <= 2048 and 1 <= height <= 2048 and depth == 8 and typ in (2, 6)
                    and enc == flt == interlace == 0):
                raise invalid
            header = raw[:pos]
            stride = 1 + width * (4 if typ == 6 else 3)
        elif kind == b"IDAT":
            compressed.extend(data)
        elif kind == b"IEND":
            if length or pos != len(raw) or not compressed:
                raise invalid
            stream = zlib.decompressobj()
            try:
                pixels = stream.decompress(compressed, height * stride + 1)
            except zlib.error as exc:
                raise invalid from exc
            if (not stream.eof or stream.unused_data or len(pixels) != stride * height
                    or max(pixels[::stride]) > 4):
                raise invalid
            payload = b"IDAT" + compressed
            return header + struct.pack(">I", len(compressed)) + payload + struct.pack(">I", zlib.crc32(payload)) + raw[-12:]
        elif not kind[0] & 32:
            raise invalid
    raise invalid


def mp4_boxes(data):
    pos = 0
    while pos + 8 <= len(data):
        size, tag = struct.unpack_from(">I4s", data, pos)
        head = 8
        if not size:
            size = len(data) - pos
        elif size == 1 and pos + 16 <= len(data):
            size = struct.unpack_from(">Q", data, pos+8)[0]
            head = 16
        if not head <= size <= len(data) - pos:
            raise WorkError("Invalid MP4 box.")
        yield tag, data[pos+head:pos+size]
        pos += size
    if pos != len(data):
        raise WorkError("Truncated MP4 file.")


def checked_video(upload):
    if not 64 <= upload.size <= LIMIT:
        raise WorkError("Choose a video up to 5 MB.")
    raw = upload.read()
    if upload.content_type == "video/mp4" and raw[4:8] == b"ftyp":
        media = video = False
        for tag, content in mp4_boxes(memoryview(raw)):
            if tag == b"mdat" and content:
                media = True
            if tag == b"moov":
                video = any(handler[8:12] == b"vide"
                            for name, track in mp4_boxes(content) if name == b"trak"
                            for box, mdia in mp4_boxes(track) if box == b"mdia"
                            for kind, handler in mp4_boxes(mdia) if kind == b"hdlr")
        if video and media:
            return raw
    if upload.content_type == "video/webm" and raw.startswith(bytes.fromhex("1a45dfa3")):
        # EBML DocType, Segment, Tracks, video codec ID and Cluster.
        if (b"\x42\x82\x84webm" in raw[:128] and b"\x18\x53\x80\x67" in raw[:256]
                and b"\x16\x54\xae\x6b" in raw and b"\x1f\x43\xb6\x75" in raw
                and any(codec in raw for codec in (b"V_VP8", b"V_VP9", b"V_AV1"))):
            return raw
    raise WorkError("Choose an MP4 or WebM with a video track.")


def attach(actor, task, upload, finding=None):
    if task.images.count() >= 12:
        raise WorkError("This task already has 12 attachments.")
    video = upload.content_type in ("video/mp4", "video/webm")
    media = checked_video(upload) if video else checked_png(upload)
    item = Attachment.objects.create(author=actor, brick=task, finding=finding, png=media,
                                     media_type=upload.content_type if video else None)
    stage = task_stage(task)
    action = "attached a video" if video else "attached an image"
    Activity.objects.create(brick=task, actor=actor, text=action if not finding else "attached proof to the result",
                            transition={"kind":"image", "image":item.pk, "before":stage, "after":stage})
    return item
