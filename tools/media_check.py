"""Check presentation media offline with the Python standard library."""
from pathlib import Path
import struct


def playback_time(src):
    """Read movie duration from mvhd without FFmpeg."""
    with src.open('rb') as f:
        while rec:=f.read(8):
            size,kind=struct.unpack('>I4s',rec)
            if kind==b'moov':
                box=f.read(size-8)
                start=box.index(b'mvhd')+4
                if box[start]:
                    scale,units=struct.unpack_from('>IQ',box,start+20)
                else:
                    scale,units=struct.unpack_from('>II',box,start+12)
                return round(units/scale,3)
            if size<8:
                break
            f.seek(size-8,1)
    raise ValueError(src)


def check_comparisons():
    root = Path(__file__).resolve().parents[1] / "docs/media"
    for name, count, fps in [
        ("warehouse", 120, 30), ("comparisons/head", 115, 30),
        ("comparisons/wrist", 115, 30), ("breakfast", 1173, 30),
        ("comparisons/pair", 1143, 30), ("comparisons/variations", 1173, 30),
        ("grip", 430, 15),
    ]:
        movie = root / (name + ".mp4")
        assert movie.with_suffix(".jpg").is_file(), name
        assert abs(playback_time(movie) - count/fps) < .002, name
        # Each published comparison is one silent video track with a sample table.
        payload = movie.read_bytes()
        start = payload.index(b"stsz")
        assert struct.unpack_from(">I", payload, start+12)[0] == count, name
    print("VIDEO  7 edited comparisons with matching durations, frame counts and posters")
