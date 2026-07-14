"""Split a finished audiobook video into chapter-group YouTube parts."""

from __future__ import annotations

import json
import logging
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from youtube_book_agent.domain.value_objects import ChapterNarration, ScriptDocument, SeoPackage

logger = logging.getLogger(__name__)

_CHAPTERS_PER_PART = 5


@dataclass(frozen=True, slots=True)
class VideoPart:
    """One cut of the full video for series upload."""

    index: int
    path: Path
    start_chapter: int
    end_chapter: int
    title: str
    description: str
    start_sec: float
    duration_sec: float


def probe_duration_seconds(ffmpeg_bin: str | Path, media_path: Path) -> float:
    """Return media duration via ffprobe (ffmpeg sibling)."""
    ffmpeg = Path(ffmpeg_bin)
    probe = ffmpeg.with_name("ffprobe.exe" if ffmpeg.suffix.lower() == ".exe" else "ffprobe")
    if not probe.is_file():
        probe = Path("ffprobe")
    cmd = [
        str(probe),
        "-v",
        "error",
        "-show_entries",
        "format=duration",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(media_path),
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if completed.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {completed.stderr.strip() or completed.stdout}")
    return float(completed.stdout.strip())


def _word_count(text: str) -> int:
    return max(1, len(re.findall(r"\b\w+\b", text)))


def _section_word_weights(script: ScriptDocument) -> list[tuple[str, int]]:
    """Return ordered (label, words) for proportional time cuts."""
    sections = script.sections
    weights: list[tuple[str, int]] = [
        ("hook", _word_count(sections.hook)),
        ("introduction", _word_count(sections.introduction)),
    ]
    if sections.chapters:
        for chapter in sections.chapters:
            label = f"chapter:{chapter.number}"
            body = f"Chapter {chapter.number}. {chapter.title}. {chapter.narration}"
            weights.append((label, _word_count(body)))
    else:
        weights.append(("main", _word_count(sections.main_lessons)))
        weights.append(("examples", _word_count(sections.practical_examples)))
    weights.append(("conclusion", _word_count(sections.conclusion)))
    weights.append(("cta", _word_count(sections.call_to_action)))
    return weights


def chapter_groups(
    chapters: tuple[ChapterNarration, ...],
    *,
    chapters_per_part: int = _CHAPTERS_PER_PART,
) -> list[tuple[ChapterNarration, ...]]:
    if not chapters:
        return []
    size = max(1, chapters_per_part)
    return [chapters[i : i + size] for i in range(0, len(chapters), size)]


def plan_part_timings(
    script: ScriptDocument,
    total_duration: float,
    *,
    chapters_per_part: int = _CHAPTERS_PER_PART,
) -> list[tuple[float, float, tuple[ChapterNarration, ...]]]:
    """Map chapter groups to (start_sec, duration_sec) on the full timeline."""
    chapters = script.sections.chapters
    groups = chapter_groups(chapters, chapters_per_part=chapters_per_part)
    if not groups:
        return [(0.0, total_duration, ())]

    weights = _section_word_weights(script)
    total_words = sum(w for _, w in weights) or 1
    # Time per word along the continuous narration.
    cursor = 0.0
    # Accumulate seconds for each label.
    label_spans: dict[str, tuple[float, float]] = {}
    for label, words in weights:
        dur = total_duration * (words / total_words)
        label_spans[label] = (cursor, dur)
        cursor += dur

    parts: list[tuple[float, float, tuple[ChapterNarration, ...]]] = []
    for index, group in enumerate(groups):
        first = group[0]
        last = group[-1]
        start_label = f"chapter:{first.number}"
        end_label = f"chapter:{last.number}"
        start_sec = label_spans.get(start_label, (0.0, 0.0))[0]
        end_start, end_dur = label_spans.get(end_label, (total_duration, 0.0))
        end_sec = end_start + end_dur
        # First part also includes hook + introduction.
        if index == 0:
            hook_start = label_spans.get("hook", (0.0, 0.0))[0]
            start_sec = hook_start
        # Last part also includes conclusion + CTA.
        if index == len(groups) - 1:
            cta_start, cta_dur = label_spans.get("cta", (total_duration, 0.0))
            end_sec = cta_start + cta_dur
        duration = max(1.0, end_sec - start_sec)
        parts.append((start_sec, duration, group))
    return parts


def cut_video_part(
    *,
    ffmpeg_bin: str | Path,
    source_video: Path,
    output_path: Path,
    start_sec: float,
    duration_sec: float,
) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(ffmpeg_bin),
        "-y",
        "-ss",
        f"{start_sec:.3f}",
        "-i",
        str(source_video),
        "-t",
        f"{duration_sec:.3f}",
        "-c",
        "copy",
        str(output_path),
    ]
    completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if completed.returncode != 0 or not output_path.is_file():
        # Copy can fail on keyframes; re-encode fallback.
        cmd = [
            str(ffmpeg_bin),
            "-y",
            "-ss",
            f"{start_sec:.3f}",
            "-i",
            str(source_video),
            "-t",
            f"{duration_sec:.3f}",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "23",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            str(output_path),
        ]
        completed = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if completed.returncode != 0 or not output_path.is_file():
            raise RuntimeError(f"ffmpeg part cut failed: {completed.stderr[-800:]}")
    return output_path


def build_parts(
    *,
    ffmpeg_bin: str | Path,
    script: ScriptDocument,
    source_video: Path,
    output_dir: Path,
    base_seo: SeoPackage,
    chapters_per_part: int = _CHAPTERS_PER_PART,
) -> list[VideoPart]:
    """Cut full video into chapter-group parts and return metadata."""
    duration = probe_duration_seconds(ffmpeg_bin, source_video)
    timings = plan_part_timings(script, duration, chapters_per_part=chapters_per_part)
    output_dir.mkdir(parents=True, exist_ok=True)
    parts: list[VideoPart] = []
    total_parts = len(timings)
    book = script.book_title.strip()
    for index, (start_sec, dur, group) in enumerate(timings, start=1):
        if group:
            ch_start = group[0].number
            ch_end = group[-1].number
            title = f"{book} — Part {index}/{total_parts} (Ch {ch_start}–{ch_end})"
            desc = (
                f"{base_seo.description}\n\n"
                f"This is part {index} of {total_parts}, covering chapters {ch_start}–{ch_end}."
            )
        else:
            ch_start = 1
            ch_end = 1
            title = f"{book} — Part {index}/{total_parts}"
            desc = base_seo.description
        if len(title) > 100:
            title = title[:97] + "..."
        out = output_dir / f"part_{index:02d}.mp4"
        cut_video_part(
            ffmpeg_bin=ffmpeg_bin,
            source_video=source_video,
            output_path=out,
            start_sec=start_sec,
            duration_sec=dur,
        )
        parts.append(
            VideoPart(
                index=index,
                path=out,
                start_chapter=ch_start,
                end_chapter=ch_end,
                title=title,
                description=desc,
                start_sec=start_sec,
                duration_sec=dur,
            )
        )
        logger.info(
            "Created video part %s/%s (%s–%ss)",
            index,
            total_parts,
            f"{start_sec:.1f}",
            f"{start_sec + dur:.1f}",
            extra={"stage": "render_video", "job_id": "-"},
        )
    return parts


def write_parts_manifest(path: Path, parts: list[VideoPart]) -> Path:
    payload = [
        {
            "index": p.index,
            "path": str(p.path),
            "start_chapter": p.start_chapter,
            "end_chapter": p.end_chapter,
            "title": p.title,
            "description": p.description,
            "start_sec": p.start_sec,
            "duration_sec": p.duration_sec,
        }
        for p in parts
    ]
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def read_parts_manifest(path: Path) -> list[dict[str, object]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("parts manifest must be a list")
    return raw
