import { Pause, Play, RotateCcw, RotateCw, Volume1, Volume2, VolumeX } from "lucide-react";
import { type KeyboardEvent, type PointerEvent, type RefObject, useCallback, useEffect, useImperativeHandle, useRef, useState } from "react";
import { clock } from "../lib/format";
import { useApi } from "../lib/hooks";
import { IconButton } from "./ui";

export interface PlayerHandle {
  seek: (seconds: number) => void;
}

interface Props {
  id: string;
  duration: number;
  /** Stretches with uncertain speech, shown under the waveform. */
  marks: { start: number; end: number; kind: "uncertain" | "unclear" }[];
  onTime: (seconds: number, playing: boolean) => void;
  handle: RefObject<PlayerHandle | null>;
}

const SPEEDS = [0.5, 0.75, 1, 1.25, 1.5, 2];
const HEIGHT = 72;

function stored(key: string, fallback: number): number {
  const raw = localStorage.getItem(key);
  const value = raw === null ? Number.NaN : Number(raw);
  return Number.isFinite(value) ? value : fallback;
}

export function Player({ id, duration, marks, onTime, handle }: Props) {
  const audio = useRef<HTMLAudioElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const track = useRef<HTMLDivElement>(null);
  const { data: peaks } = useApi<number[]>(`/recordings/${id}/peaks`);
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [speed, setSpeed] = useState(() => (SPEEDS.includes(stored("speed", 1)) ? stored("speed", 1) : 1));
  const [volume, setVolume] = useState(() => Math.min(1, Math.max(0, stored("volume", 1))));
  const [muted, setMuted] = useState(false);
  const [width, setWidth] = useState(0);
  const [hover, setHover] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const dragging = useRef(false);

  const seek = useCallback(
    (seconds: number) => {
      const target = Math.min(Math.max(seconds, 0), Math.max(duration - 0.05, 0));
      if (audio.current) audio.current.currentTime = target;
      setTime(target);
      onTime(target, !(audio.current?.paused ?? true));
    },
    [duration, onTime],
  );
  useImperativeHandle(handle, () => ({ seek }), [seek]);

  const toggle = useCallback(() => {
    const element = audio.current;
    if (!element) return;
    if (element.paused) element.play().catch(() => setFailed(true));
    else element.pause();
  }, []);

  useEffect(() => {
    if (audio.current) audio.current.playbackRate = speed;
    localStorage.setItem("speed", String(speed));
  }, [speed]);
  useEffect(() => {
    if (audio.current) {
      audio.current.volume = volume;
      audio.current.muted = muted;
    }
    localStorage.setItem("volume", String(volume));
  }, [volume, muted]);

  // "timeupdate" fires only a few times per second; follow the sound smoothly while it plays.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    const tick = () => {
      if (audio.current && !dragging.current) {
        setTime(audio.current.currentTime);
        onTime(audio.current.currentTime, true);
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, onTime]);

  useEffect(() => {
    const keys = (event: globalThis.KeyboardEvent) => {
      if (!event.ctrlKey || event.altKey || event.metaKey) return;
      const action = { Space: toggle, Comma: () => seek((audio.current?.currentTime ?? 0) - 5), Period: () => seek((audio.current?.currentTime ?? 0) + 5) }[event.code];
      if (action) {
        event.preventDefault();
        action();
      }
    };
    window.addEventListener("keydown", keys);
    return () => window.removeEventListener("keydown", keys);
  }, [toggle, seek]);

  useEffect(() => {
    if (!track.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.floor(entry.contentRect.width)));
    observer.observe(track.current);
    return () => observer.disconnect();
  }, []);

  const playedPixels = duration ? Math.round((time / duration) * width) : 0;
  useEffect(() => {
    const element = canvas.current;
    if (!element || !width) return;
    const ratio = window.devicePixelRatio || 1;
    element.width = width * ratio;
    element.height = HEIGHT * ratio;
    const context = element.getContext("2d")!;
    context.scale(ratio, ratio);
    const css = getComputedStyle(element);
    const played = css.getPropertyValue("--wave-played");
    const rest = css.getPropertyValue("--wave-rest");
    const middle = (HEIGHT - 10) / 2;
    const count = Math.floor(width / 3);
    for (let i = 0; i < count; i++) {
      let level = 0;
      if (peaks?.length) {
        const a = Math.floor((i / count) * peaks.length);
        const b = Math.max(a + 1, Math.floor(((i + 1) / count) * peaks.length));
        for (let j = a; j < b; j++) level = Math.max(level, peaks[j]);
      }
      const h = Math.max(1, (level / 100) * (middle - 2));
      context.fillStyle = i * 3 < playedPixels ? played : rest;
      context.fillRect(i * 3, middle - h, 2, h * 2);
    }
    for (const kind of ["uncertain", "unclear"] as const) {
      context.fillStyle = css.getPropertyValue(kind === "unclear" ? "--mark-unclear" : "--mark-uncertain");
      for (const mark of marks) {
        if (mark.kind !== kind) continue;
        const x = (mark.start / duration) * width;
        context.fillRect(x, HEIGHT - 6, Math.max(2, ((mark.end - mark.start) / duration) * width), 4);
      }
    }
  }, [peaks, width, playedPixels, marks, duration]);

  const position = (event: PointerEvent) => {
    const box = track.current!.getBoundingClientRect();
    return Math.min(Math.max((event.clientX - box.left) / box.width, 0), 1) * duration;
  };

  const trackKeys = (event: KeyboardEvent) => {
    const step = { ArrowLeft: -5, ArrowRight: 5, PageDown: -30, PageUp: 30 }[event.key];
    if (step) seek(time + step);
    else if (event.key === "Home") seek(0);
    else if (event.key === "End") seek(duration);
    else if (event.key === " ") toggle();
    else return;
    event.preventDefault();
  };

  const VolumeIcon = muted || volume === 0 ? VolumeX : volume < 0.5 ? Volume1 : Volume2;
  return (
    <section className="player" aria-label="Səs pleyeri">
      <audio
        ref={audio}
        src={`/api/recordings/${id}/audio`}
        preload="metadata"
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onError={() => setFailed(true)}
        onLoadedMetadata={(e) => {
          e.currentTarget.playbackRate = speed;
          e.currentTarget.volume = volume;
        }}
      />
      <div
        className="wave"
        ref={track}
        role="slider"
        tabIndex={0}
        aria-label="Səsdəki mövqe"
        aria-valuemin={0}
        aria-valuemax={Math.round(duration)}
        aria-valuenow={Math.round(time)}
        aria-valuetext={clock(time)}
        onKeyDown={trackKeys}
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId);
          dragging.current = true;
          seek(position(event));
        }}
        onPointerMove={(event) => {
          setHover(position(event));
          if (dragging.current) seek(position(event));
        }}
        onPointerUp={() => (dragging.current = false)}
        onPointerCancel={() => (dragging.current = false)}
        onPointerLeave={() => setHover(null)}
      >
        <canvas ref={canvas} style={{ width: "100%", height: HEIGHT }} />
        <span className="playhead" style={{ left: `${duration ? (time / duration) * 100 : 0}%` }} />
        {hover !== null && (
          <span className="wave-time" style={{ left: `${(hover / duration) * 100}%` }}>
            {clock(hover)}
          </span>
        )}
      </div>
      <div className="controls">
        <div className="transport">
          <IconButton label="5 saniyə geri (Ctrl+,)" className="skip-btn" onClick={() => seek(time - 5)}>
            <RotateCcw aria-hidden />
            <span aria-hidden>5</span>
          </IconButton>
          <button type="button" className="play-btn" aria-label={playing ? "Dayandır" : "Oxut"} title={`${playing ? "Dayandır" : "Oxut"} (Ctrl+Boşluq)`} onClick={toggle}>
            {playing ? <Pause aria-hidden /> : <Play aria-hidden />}
          </button>
          <IconButton label="5 saniyə irəli (Ctrl+.)" className="skip-btn" onClick={() => seek(time + 5)}>
            <RotateCw aria-hidden />
            <span aria-hidden>5</span>
          </IconButton>
          <span className="time">
            <strong>{clock(time)}</strong> / {clock(duration)}
          </span>
        </div>
        <div className="segmented" role="group" aria-label="Oxutma sürəti">
          {SPEEDS.map((value) => (
            <button key={value} type="button" aria-pressed={speed === value} onClick={() => setSpeed(value)}>
              {String(value).replace(".", ",")}x
            </button>
          ))}
        </div>
        <div className="volume">
          <IconButton label={muted ? "Səsi aç" : "Səsi kəs"} onClick={() => setMuted(!muted)}>
            <VolumeIcon aria-hidden />
          </IconButton>
          <input
            type="range"
            min={0}
            max={100}
            value={muted ? 0 : Math.round(volume * 100)}
            aria-label="Səs səviyyəsi"
            style={{ "--fill": `${muted ? 0 : volume * 100}%` } as React.CSSProperties}
            onChange={(e) => {
              setMuted(false);
              setVolume(Number(e.target.value) / 100);
            }}
          />
        </div>
      </div>
      {failed && <p className="player-error">Səsi oxutmaq alınmadı. Səhifəni yeniləyin.</p>}
    </section>
  );
}
