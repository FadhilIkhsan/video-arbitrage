"""Format registry and codec compatibility profiles for scaling across formats."""

from dataclasses import dataclass

SUPPORTED_INPUT_FORMATS: set[str] = {
    "ts",
    "mov",
    "mkv",
    "webm",
    "avi",
    "flv",
    "m4v",
    "mp4",
}


@dataclass(frozen=True)
class TargetProfile:
    extension: str
    remux_video_codecs: frozenset[str]
    remux_audio_codecs: frozenset[str]
    fallback_video_codec: str
    fallback_audio_codec: str
    extra_output_args: tuple[str, ...] = ()


TARGET_PROFILES: dict[str, TargetProfile] = {
    "mp4": TargetProfile(
        extension="mp4",
        remux_video_codecs=frozenset({"h264", "hevc", "av1"}),
        remux_audio_codecs=frozenset({"aac", "mp3"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
        extra_output_args=("-movflags", "+faststart"),
    ),
    "mov": TargetProfile(
        extension="mov",
        remux_video_codecs=frozenset({"h264", "hevc", "prores"}),
        remux_audio_codecs=frozenset({"aac", "pcm_s16le", "pcm_s24le"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
        extra_output_args=("-movflags", "+faststart"),
    ),
    "mkv": TargetProfile(
        extension="mkv",
        remux_video_codecs=frozenset({"h264", "hevc", "vp9", "av1"}),
        remux_audio_codecs=frozenset({"aac", "opus", "mp3", "flac", "ac3"}),
        fallback_video_codec="libx264",
        fallback_audio_codec="aac",
    ),
}
