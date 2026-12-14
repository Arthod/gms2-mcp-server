"""Validate imported audio and build GameMaker sound metadata."""

from __future__ import annotations

import math
import struct
from io import BytesIO
from pathlib import Path
from typing import Any, BinaryIO

from mutagen import MutagenError
from mutagen.mp3 import MP3
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE

MAX_SOUND_BYTES = 256 * 1024 * 1024
PLAYBACK_MODES = {
    "uncompressed": 0,
    "compressed": 1,
    "uncompress_on_load": 2,
    "streamed": 3,
}
_DECODERS = {".wav": WAVE, ".mp3": MP3, ".ogg": OggVorbis}


def _sound_input(path: str) -> tuple[Path, type, int]:
    source = Path(path).expanduser().resolve()
    decoder = _DECODERS.get(source.suffix.lower())
    if decoder is None:
        raise ValueError("Sound source must be WAV, MP3, or OGG Vorbis")
    if not source.is_file():
        raise ValueError(f"Sound source not found: {source}")
    size = source.stat().st_size
    if not 0 < size <= MAX_SOUND_BYTES:
        raise ValueError("Sound source must be at most 256 MiB and nonempty")
    return source, decoder, size


def _sound_details(source: Path, audio: Any, size: int) -> dict[str, Any]:
    duration = float(audio.info.length)
    sample_rate = int(audio.info.sample_rate)
    channels = int(audio.info.channels)
    if not math.isfinite(duration) or duration <= 0 or sample_rate <= 0 or channels <= 0:
        raise ValueError(f"Invalid sound properties: {source}")
    return {
        "duration": duration, "sample_rate": sample_rate,
        "channels": channels, "bytes": size,
    }


def _check_wave_data(stream: BinaryIO, size: int) -> None:
    header = stream.read(12)
    if len(header) != 12 or header[:4] != b"RIFF" or header[8:] != b"WAVE":
        raise ValueError("Invalid WAV container")
    riff_end = 8 + struct.unpack_from("<I", header, 4)[0]
    if riff_end > size:
        raise ValueError("Truncated WAV container")
    while stream.tell() + 8 <= riff_end:
        kind, length = struct.unpack("<4sI", stream.read(8))
        end = stream.tell() + length
        if end > riff_end:
            raise ValueError("Truncated WAV chunk")
        if kind == b"data":
            if length == 0:
                raise ValueError("WAV audio data is empty")
            return
        stream.seek(end + (length % 2))
    raise ValueError("WAV audio data is missing")


def _decode_sound(source: Path, stream: BinaryIO, decoder: type, size: int) -> dict[str, Any]:
    try:
        if decoder is WAVE:
            _check_wave_data(stream, size)
            stream.seek(0)
        return _sound_details(source, decoder(stream), size)
    except (MutagenError, AttributeError, ValueError, OSError, struct.error) as exc:
        raise ValueError(f"Cannot decode sound source: {source}: {exc}") from exc


def sound_info(path: str) -> dict[str, Any]:
    """Inspect a source without loading the whole file into memory."""
    source, decoder, size = _sound_input(path)
    with source.open("rb") as stream:
        return _decode_sound(source, stream, decoder, size)


def sound_source(path: str) -> tuple[Path, bytes, dict[str, Any]]:
    """Read one supported audio file and verify the imported byte snapshot."""
    source, decoder, size = _sound_input(path)
    content = source.read_bytes()
    if len(content) != size or len(content) > MAX_SOUND_BYTES:
        raise ValueError(f"Sound source changed while reading: {source}")
    return source, content, _decode_sound(source, BytesIO(content), decoder, size)


def sound_metadata(name: str, filename: str, duration: float) -> dict[str, Any]:
    """Use the GameMaker 2024 sound resource layout and conservative export defaults."""
    return {
        "$GMSound": "", "%Name": name,
        "audioGroupId": {"name": "audiogroup_default",
                         "path": "audiogroups/audiogroup_default"},
        "bitDepth": 1, "bitRate": 128, "compression": 0,
        "conversionMode": 0, "duration": duration,
        "name": name,
        "parent": {"name": "Sounds", "path": "folders/Sounds.yy"},
        "preload": False, "resourceType": "GMSound",
        "resourceVersion": "2.0", "sampleRate": 44100,
        "soundFile": filename, "type": 1, "volume": 1.0,
    }


def sound_filename(directory: Path, filename: object) -> Path:
    """Reject metadata paths that could escape the sound resource directory."""
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise ValueError("Sound metadata has an invalid source filename")
    if Path(filename).suffix.lower() not in _DECODERS:
        raise ValueError("Sound metadata has an unsupported source format")
    return directory / filename
