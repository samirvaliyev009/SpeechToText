"""Speech recognition: turns 16 kHz PCM into timed, confidence-rated text.

Long recordings are processed in blocks of a few minutes that are cut at quiet
moments. That keeps memory use flat, gives real progress and lets an
interrupted job continue from the last finished block.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

SAMPLE_RATE = 16000

WINDOW = 28.0  # longest stretch that is decoded at once; Whisper's own limit is 30 seconds
MIXED_PASSAGE = 15.0  # shorter passages when the language can change
MISSED_SECONDS = 3.5

BLOCK_SECONDS = 240
BLOCK_SEARCH = 30  # look this far on both sides of the target for the quietest cut

# The model is usually confident even when it is wrong, so the limit for words must be high. In the
# measurements described in README.md, 0.85 marks 9% of the words and more than half of those are wrong.
WORD_UNCERTAIN = 0.85
WORD_DOUBTFUL = 0.6  # 2% of the words, more than 80% of them wrong: the whole line is marked
SEGMENT_UNCERTAIN = 0.85
SEGMENT_UNCLEAR = 0.4
LOGPROB_UNCLEAR = -1.0

UNCLEAR_TEXT = "[anlaşılmır]"

# Languages that the automatic detection may return.
AUTO_LANGUAGES = ("az", "tr", "ru", "en")

# Whisper takes about half of all Azerbaijani recordings for Turkish. The two are still clearly
# separable: for Azerbaijani, log(p(az) / p(tr)) stays above -3.6, for Turkish it stays below -4.9.
AZ_LOG_PRIOR = 4.2

# Subtitle credits that Whisper has learned from video subtitles and writes during silence.
_CREDITS = re.compile(r"^\W*(altyaz[ıi]\b.*|sub(title)?s by .*|субтитры .*|редактор субтитров .*)$", re.IGNORECASE)

_VAD = {"threshold": 0.45, "min_speech_duration_ms": 200, "min_silence_duration_ms": 600, "speech_pad_ms": 300}


@dataclass
class Piece:
    """One line of the transcript."""

    start: float
    end: float
    text: str
    confidence: str
    score: float
    language: str
    words: list[list] = field(default_factory=list)
    guess: str | None = None

    def as_dict(self) -> dict:
        return self.__dict__


def load_pcm(path: Path) -> np.ndarray:
    return np.memmap(path, dtype=np.int16, mode="r")


def next_cut(pcm: np.ndarray, start: int) -> int:
    """End of the block that begins at sample ``start``, placed at the quietest nearby moment."""
    total = len(pcm)
    if total - start <= (BLOCK_SECONDS + 2 * BLOCK_SEARCH) * SAMPLE_RATE:
        return total
    left = start + (BLOCK_SECONDS - BLOCK_SEARCH) * SAMPLE_RATE
    window = pcm[left : left + 2 * BLOCK_SEARCH * SAMPLE_RATE].astype(np.float32)
    step = SAMPLE_RATE // 20
    frames = window[: len(window) // step * step].reshape(-1, step)
    energy = np.sqrt((frames**2).mean(axis=1))
    smooth = np.convolve(energy, np.ones(9) / 9, mode="same")
    smooth[:5] = smooth[-5:] = np.inf
    return left + int(np.argmin(smooth)) * step + step // 2


def to_float(pcm: np.ndarray, boost: bool) -> np.ndarray:
    audio = pcm.astype(np.float32) / 32768.0
    if not boost or len(audio) < SAMPLE_RATE:
        return audio
    step = SAMPLE_RATE // 10
    frames = audio[: len(audio) // step * step].reshape(-1, step)
    loud = float(np.percentile(np.sqrt((frames**2).mean(axis=1)), 95))
    if 0.0003 < loud < 0.05:  # quiet speech: raise it linearly, which cannot distort it
        audio = np.clip(audio * min(0.1 / loud, 30.0), -1.0, 1.0)
    return audio


class Engine:
    def __init__(self, model_path: str, detector_path: str | None, device: str, compute_type: str, threads: int = 0):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            model_path, device=device, compute_type=compute_type, cpu_threads=threads, local_files_only=True
        )
        # Models tuned for Azerbaijani call every language Azerbaijani, so a small general model decides.
        self._detector_path = detector_path
        self._detector = None if detector_path else self.model

    @property
    def detector(self):
        if self._detector is None:
            from faster_whisper import WhisperModel

            self._detector = WhisperModel(
                self._detector_path, device="cpu", compute_type="int8", cpu_threads=2, local_files_only=True
            )
        return self._detector

    # -- language -----------------------------------------------------------------------------

    def language_scores(self, audio: np.ndarray, candidates=AUTO_LANGUAGES) -> dict[str, float]:
        """Probabilities of the candidate languages, corrected for Whisper's bias towards Turkish."""
        _, _, found = self.detector.detect_language(audio[: 30 * SAMPLE_RATE])
        probabilities = dict(found)
        logs = np.array([np.log(max(probabilities.get(name, 0.0), 1e-9)) for name in candidates])
        logs[[name == "az" for name in candidates]] += AZ_LOG_PRIOR
        weights = np.exp(logs - logs.max())
        return dict(zip(candidates, (weights / weights.sum()).tolist()))

    def speech_chunks(self, audio: np.ndarray, max_seconds: float) -> list[tuple[int, int]]:
        from faster_whisper.vad import VadOptions, get_speech_timestamps

        spans = get_speech_timestamps(audio, VadOptions(**_VAD, max_speech_duration_s=max_seconds))
        return [(s["start"], s["end"]) for s in spans]

    def detect_language(self, pcm: np.ndarray) -> tuple[str, float]:
        """Look at up to three passages spread across the recording.

        Returns "az+ru" when some passages are Azerbaijani and others Russian.
        """
        total = len(pcm)
        window = 60 * SAMPLE_RATE
        starts = [0] if total <= window else [0, (total - window) // 2, total - window]
        if window < total < 2 * window:
            starts = [0, total - window]
        results: list[dict[str, float]] = []
        seconds = {"az": 0.0, "ru": 0.0}
        for start in starts:
            audio = to_float(pcm[start : start + window], boost=True)
            spans = self.speech_chunks(audio, MIXED_PASSAGE)
            if not spans:
                continue
            speech = np.concatenate([audio[a:b] for a, b in spans])
            if len(speech) < SAMPLE_RATE:
                continue
            results.append(self.language_scores(speech))
            for a, b in spans:
                if b - a >= 2.5 * SAMPLE_RATE:
                    scores = self.language_scores(audio[a:b], ("az", "ru"))
                    seconds[max(scores, key=scores.get)] += (b - a) / SAMPLE_RATE
        if not results:
            return "az", 0.0
        mean = {name: sum(r[name] for r in results) / len(results) for name in AUTO_LANGUAGES}
        best = max(mean, key=mean.get)
        if best in seconds and min(seconds.values()) >= 0.12 * sum(seconds.values()) > 0:
            return "az+ru", 1.0
        return best, mean[best]

    # -- transcription --------------------------------------------------------------------------

    def run(
        self,
        source: Path,
        language: str,
        vocabulary: str,
        boost: bool,
        start_at: float,
        emit: Callable[..., None],
    ) -> None:
        pcm = load_pcm(source)
        if language == "auto":
            language, probability = self.detect_language(pcm)
            if language != "az+ru":
                emit("language", language=language, probability=probability)
        elif language != "az+ru":
            emit("language", language=language, probability=None)

        seen: dict[str, float] = {}
        position = min(int(start_at * SAMPLE_RATE), len(pcm))
        guard = RepetitionGuard()
        while position < len(pcm):
            end = next_cut(pcm, position)
            offset = position / SAMPLE_RATE
            audio = to_float(pcm[position:end], boost)
            for name, segment in self._recognise(audio, language, vocabulary):
                emit("progress", position=offset + segment.end)
                pieces = [p for p in to_pieces(segment, name, offset) if guard.accept(p)]
                for piece in pieces:
                    seen[name] = seen.get(name, 0.0) + piece.end - piece.start
                if pieces:
                    emit("segments", items=[p.as_dict() for p in pieces])
            position = end
            emit("checkpoint", position=position / SAMPLE_RATE)
        if language == "az+ru" and seen:
            total = sum(seen.values()) or 1.0
            names = sorted(seen, key=seen.get, reverse=True)
            emit("language", language="+".join(names), probability=seen[names[0]] / total if len(names) > 1 else None)

    def _recognise(self, audio: np.ndarray, language: str, vocabulary: str) -> Iterator[tuple[str, object]]:
        """Recognise a block passage by passage.

        Whisper normally reads fixed 30-second windows. When such a window ends in the middle of a
        sentence, the rest of the sentence is sometimes skipped without any sign of it. Here every
        window holds complete passages of speech, and speech that got no words is tried again alone.
        """
        for name, group in self._groups(audio, language):
            segments = self._decode(audio, group[0][0], group[-1][1], name, vocabulary)
            missed = [p for p in group if _is_missed(p, segments)]
            if missed and len(group) > 1:
                for passage in missed:
                    # Replace whatever the first attempt had inside this passage.
                    start, end = passage[0] / SAMPLE_RATE, passage[1] / SAMPLE_RATE
                    segments = [s for s in segments if not start <= (s.start + s.end) / 2 <= end]
                    segments += self._decode(audio, *passage, name, vocabulary)
                segments.sort(key=lambda s: s.start)
                missed = [p for p in missed if _is_missed(p, segments)]
            found: list[tuple[float, object]] = [(s.start, s) for s in segments]
            for start, end in missed:
                if not any(s.end > start / SAMPLE_RATE and s.start < end / SAMPLE_RATE for s in segments):
                    found.append((start / SAMPLE_RATE, Unrecognised(start / SAMPLE_RATE, end / SAMPLE_RATE)))
            for _, item in sorted(found, key=lambda pair: pair[0]):
                yield name, item

    def _groups(self, audio: np.ndarray, language: str) -> Iterator[tuple[str, list[tuple[int, int]]]]:
        """Speech passages, joined while they fit into one window and share a language."""
        mixed = language == "az+ru"
        group: list[tuple[int, int]] = []
        current = language
        for start, end in self.speech_chunks(audio, MIXED_PASSAGE if mixed else WINDOW):
            name = language
            if mixed:
                scores = self.language_scores(audio[start:end], ("az", "ru"))
                name = max(scores, key=scores.get)
            if group and (name != current or end - group[0][0] > WINDOW * SAMPLE_RATE):
                yield current, group
                group = []
            group.append((start, end))
            current = name
        if group:
            yield current, group

    def _decode(self, audio: np.ndarray, start: int, end: int, language: str, vocabulary: str) -> list:
        segments, _ = self.model.transcribe(
            audio[start:end],
            language=language,
            task="transcribe",  # never translate
            beam_size=5,
            # A few fallback temperatures rescue difficult passages. The higher ones that Whisper
            # tries by default mostly produce invented text, so they are left out.
            temperature=[0.0, 0.2, 0.4],
            compression_ratio_threshold=2.4,
            log_prob_threshold=-1.0,
            no_speech_threshold=0.6,
            condition_on_previous_text=False,  # otherwise one repeated phrase can spread over minutes
            word_timestamps=True,
            hotwords=vocabulary or None,
        )
        offset = start / SAMPLE_RATE
        result = []
        for segment in segments:
            segment.start += offset
            segment.end += offset
            for word in segment.words or []:
                word.start += offset
                word.end += offset
            result.append(segment)
        return result


@dataclass
class Unrecognised:
    """Speech was heard here, but the model produced no words for it."""

    start: float
    end: float


def _is_missed(passage: tuple[int, int], segments: list) -> bool:
    """True when a stretch of several seconds inside the passage has no words."""
    start, end = passage[0] / SAMPLE_RATE, passage[1] / SAMPLE_RATE
    if end - start < 1.2:
        return False
    limit = max(MISSED_SECONDS, 0.3 * (end - start)) if end - start > MISSED_SECONDS else 0.8 * (end - start)
    position = start
    for segment in segments:
        for word in segment.words or []:
            if word.end <= start or word.start >= end:
                continue
            if word.start - position > limit:
                return True
            position = max(position, word.end)
    return end - position > limit


class RepetitionGuard:
    """Drops a line that the model repeats over and over (a known Whisper failure)."""

    def __init__(self, allowed: int = 2):
        self.allowed = allowed
        self.last = ""
        self.count = 0

    def accept(self, piece: Piece) -> bool:
        key = " ".join((piece.guess or piece.text).lower().split())
        if piece.confidence == "unclear" and piece.guess is None:
            return True
        self.count = self.count + 1 if key == self.last else 1
        self.last = key
        return self.count <= self.allowed


_SENTENCE_END = (".", "?", "!", "…")
_MAX_CHARS = 180
_MAX_SECONDS = 14.0


def to_pieces(segment, language: str, offset: float) -> Iterator[Piece]:
    """Split a recognised segment into short lines at sentence ends and pauses."""
    if isinstance(segment, Unrecognised):
        yield Piece(segment.start + offset, segment.end + offset, UNCLEAR_TEXT, "unclear", 0.0, language)
        return
    words = [w for w in segment.words or [] if w.word.strip()]
    if not words or _CREDITS.match(segment.text.strip()):
        return
    unclear = segment.avg_logprob < LOGPROB_UNCLEAR or segment.compression_ratio > 2.8
    group: list = []
    for index, word in enumerate(words):
        group.append(word)
        following = words[index + 1] if index + 1 < len(words) else None
        text = "".join(w.word for w in group).strip()
        length = word.end - group[0].start
        ends = following is None
        if following is not None:
            tight = not following.word.startswith(" ")  # a part of the same word or its punctuation
            sentence = word.word.rstrip().endswith(_SENTENCE_END) and len(group) >= 3
            pause = following.start - word.end >= 1.2 and len(group) >= 2
            long = (len(text) > _MAX_CHARS or length > _MAX_SECONDS) and word.word.rstrip().endswith((",", ";", ":"))
            too_long = len(text) > _MAX_CHARS * 1.6
            ends = not tight and (sentence or pause or long or too_long)
        if ends:
            yield _piece(group, text, language, offset, unclear)
            group = []


def _piece(group: list, text: str, language: str, offset: float, unclear: bool) -> Piece:
    probabilities = [float(w.probability) for w in group]
    score = float(np.mean(probabilities))
    words = [
        [w.word.strip(), round(float(w.start) + offset, 2), round(float(w.end) + offset, 2), round(float(w.probability), 3)]
        for w in group
    ]
    confidence, guess = "ok", None
    if unclear or score < SEGMENT_UNCLEAR:
        # Do not present a guess as if it were recognised speech.
        confidence, guess, text = "unclear", text, UNCLEAR_TEXT
    elif score < SEGMENT_UNCERTAIN or min(probabilities) < WORD_DOUBTFUL:
        confidence = "uncertain"
    return Piece(float(group[0].start) + offset, float(group[-1].end) + offset, text, confidence, score, language, words, guess)
