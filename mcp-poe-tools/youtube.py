import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Iterable

import yt_dlp
from youtube_transcript_api import YouTubeTranscriptApi

_YT_ID_RE = re.compile(
    r"(?:v=|youtu\.be/|/shorts/|/embed/|/live/)([A-Za-z0-9_-]{11})"
)

_YDL_OPTS: Any = {
    "quiet": True,
    "no_warnings": True,
    "skip_download": True,
}


class TranscriptUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class VideoMetadata:
    youtube_id: str
    url: str
    title: str
    channel: str
    upload_date: str
    duration_s: int
    description: str


@dataclass(frozen=True)
class TranscriptSegment:
    start: float
    duration: float
    text: str


@dataclass(frozen=True)
class VideoFetchResult:
    metadata: VideoMetadata
    language: str
    segments: list[TranscriptSegment]
    formatted: str


def extract_youtube_id(url: str) -> str | None:
    match = _YT_ID_RE.search(url)
    return match.group(1) if match else None


def fetch_video(url: str, languages: Iterable[str] = ("en", "es")) -> VideoFetchResult:
    metadata = _get_metadata(url)
    language, segments = _fetch_transcript(metadata.youtube_id, languages)
    formatted = _format_with_timestamps(segments)
    return VideoFetchResult(
        metadata=metadata,
        language=language,
        segments=segments,
        formatted=formatted,
    )


def _get_metadata(url: str) -> VideoMetadata:
    info: Any
    with yt_dlp.YoutubeDL(_YDL_OPTS) as ydl:  # type: ignore[arg-type]
        info = ydl.extract_info(url, download=False)
    if info is None:
        raise ValueError(f"yt-dlp could not extract info from {url}")

    video_id = info.get("id")
    if not video_id:
        raise ValueError(f"Missing video id in yt-dlp response for {url}")

    upload_date_raw = info.get("upload_date")
    upload_date = (
        datetime.strptime(upload_date_raw, "%Y%m%d").strftime("%Y-%m-%d")
        if upload_date_raw
        else ""
    )

    return VideoMetadata(
        youtube_id=video_id,
        url=f"https://www.youtube.com/watch?v={video_id}",
        title=info.get("title") or "",
        channel=info.get("channel") or info.get("uploader") or "",
        upload_date=upload_date,
        duration_s=int(info.get("duration") or 0),
        description=info.get("description") or "",
    )


def _fetch_transcript(
    video_id: str, languages: Iterable[str]
) -> tuple[str, list[TranscriptSegment]]:
    langs = list(languages)
    api = YouTubeTranscriptApi()
    try:
        transcript_list = api.list(video_id)
    except Exception as exc:
        raise TranscriptUnavailableError(
            f"Could not list transcripts for {video_id}: {exc}"
        ) from exc

    transcript = _pick_transcript(transcript_list, langs)
    if transcript is None:
        raise TranscriptUnavailableError(
            f"No transcript available for {video_id} (tried languages: {langs})"
        )

    fetched = transcript.fetch()
    segments = [
        TranscriptSegment(
            start=float(entry["start"]),
            duration=float(entry.get("duration", 0.0)),
            text=entry["text"].strip(),
        )
        for entry in fetched.to_raw_data()
        if entry.get("text", "").strip()
    ]
    return transcript.language_code, segments


def _pick_transcript(transcript_list, languages: list[str]):
    for lang in languages:
        try:
            return transcript_list.find_transcript([lang])
        except Exception:
            continue
    try:
        return transcript_list.find_manually_created_transcript(languages)
    except Exception:
        pass
    try:
        return transcript_list.find_generated_transcript(languages)
    except Exception:
        pass
    available = list(transcript_list)
    return available[0] if available else None


def _format_with_timestamps(segments: list[TranscriptSegment]) -> str:
    if not segments:
        return ""

    lines: list[str] = []
    paragraph_start: str | None = None
    paragraph_words: list[str] = []

    for i, seg in enumerate(segments):
        timestamp = _fmt_timestamp(seg.start)

        if paragraph_start is None:
            paragraph_start = timestamp
            paragraph_words = [seg.text]
            continue

        prev = segments[i - 1]
        pause = seg.start - (prev.start + prev.duration)
        current_len = sum(len(w) + 1 for w in paragraph_words)
        break_here = pause > 2.0 or (
            current_len > 300 and seg.text[:1].isupper()
        )

        if break_here:
            lines.append(f"{paragraph_start} {' '.join(paragraph_words)}")
            lines.append("")
            paragraph_start = timestamp
            paragraph_words = [seg.text]
        else:
            paragraph_words.append(seg.text)

    if paragraph_words and paragraph_start is not None:
        lines.append(f"{paragraph_start} {' '.join(paragraph_words)}")

    return "\n".join(lines)


def _fmt_timestamp(seconds: float) -> str:
    total = int(seconds)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"[{h:02d}:{m:02d}:{s:02d}]"
