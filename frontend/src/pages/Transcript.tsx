import { AlertCircle, ArrowLeft, Check, ChevronDown, ChevronUp, Copy, FileDown, ListRestart, RotateCcw, Save, Search, Square, Trash2, X } from "lucide-react";
import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import { useBlocker, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ExportMenu } from "../components/ExportMenu";
import { HighlightTextarea, type Mark } from "../components/HighlightTextarea";
import { Player, type PlayerHandle } from "../components/Player";
import { LiveProgress, useCancelJob } from "../components/QueueCard";
import { SegmentRow, uncertainWords } from "../components/SegmentRow";
import { TranscribeForm } from "../components/TranscribeForm";
import { Button, Dialog, IconButton, Notice, StatusBadge, useFeedback } from "../components/ui";
import { api, downloadOriginal, type RecordingDetail, type Segment } from "../lib/api";
import { useApp } from "../lib/app";
import { bytes, clock, dateTime, decimal, duration, integer, languageName } from "../lib/format";
import { useApi, useDebounced, useTitle } from "../lib/hooks";
import { findAll, type Range } from "../lib/text";
import { NotFound } from "./NotFound";

type SaveState = "saved" | "dirty" | "saving" | "error";
interface Saved {
  word_count: number;
  edited: boolean;
  segments?: Segment[];
}

const joinText = (segments: Segment[]) => segments.map((s) => s.text + s.tail).join("");
const RUNNING = ["preparing", "queued", "processing"];

export function Transcript() {
  const { id = "" } = useParams();
  return <TranscriptPage key={id} id={id} />;
}

function TranscriptPage({ id }: { id: string }) {
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const { settings, reloadQueue } = useApp();
  const { ask, fail, toast } = useFeedback();
  const { data, error, reload, setData } = useApi<RecordingDetail>(`/recordings/${id}`, (d) => (d && RUNNING.includes(d.status) ? 1500 : null));
  useTitle(data?.filename ?? "Yazı");

  const [view, setView] = useState<"segments" | "text">("segments");
  const [fullText, setFullText] = useState("");
  const [saveState, setSaveState] = useState<SaveState>("saved");
  const [retrying, setRetrying] = useState(false);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [follow, setFollow] = useState(true);
  const [query, setQuery] = useState("");
  const [matchIndex, setMatchIndex] = useState(0);
  const player = useRef<PlayerHandle | null>(null);

  const segments = useMemo(() => data?.segments ?? [], [data?.segments]);
  const segmentsRef = useRef(segments);
  segmentsRef.current = segments;
  const running = data ? RUNNING.includes(data.status) : false;
  // A new attempt keeps the earlier text visible, but edits would be lost, so it is read-only.
  const readOnly = running;

  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !running) void reloadQueue();
    wasRunning.current = running;
  }, [running, reloadQueue]);

  // "?yeniden=1" comes from the "try again" button of the dashboard.
  useEffect(() => {
    if (params.get("yeniden") && data && !running) {
      if (data.has_text) setRetrying(true);
      setParams({}, { replace: true });
    }
  }, [params, data, running, setParams]);

  // -- saving ------------------------------------------------------------------------------------

  const dirtySegments = useRef(new Map<number, { text?: string; reviewed?: boolean }>());
  const dirtyText = useRef<string | null>(null);
  const saving = useRef<Promise<boolean> | null>(null);

  const flush = useCallback(
    async (leaving = false): Promise<boolean> => {
      if (saving.current && !leaving) await saving.current;
      const changes = [...dirtySegments.current].map(([segmentId, change]) => ({ id: segmentId, ...change }));
      const text = dirtyText.current;
      if (!changes.length && text === null) return true;
      dirtySegments.current.clear();
      dirtyText.current = null;
      const run = (async () => {
        if (!leaving) setSaveState("saving");
        try {
          let result: Saved | null = null;
          if (changes.length) result = await api<Saved>(`/recordings/${id}/segments`, { method: "PATCH", body: { changes }, keepalive: leaving });
          if (text !== null) result = await api<Saved>(`/recordings/${id}/text`, { method: "PUT", body: { text }, keepalive: leaving && text.length < 15_000 });
          if (leaving) return true;
          setData((old) => old && { ...old, word_count: result!.word_count, edited: result!.edited, segments: result!.segments ?? old.segments });
          setSaveState(dirtySegments.current.size || dirtyText.current !== null ? "dirty" : "saved");
          return true;
        } catch (problem) {
          // Keep the changes, so that the next attempt includes them.
          for (const { id: segmentId, ...change } of changes) dirtySegments.current.set(segmentId, { ...change, ...dirtySegments.current.get(segmentId) });
          dirtyText.current ??= text;
          if (!leaving) {
            setSaveState("error");
            fail(problem);
          }
          return false;
        }
      })();
      saving.current = run;
      const ok = await run;
      if (saving.current === run) saving.current = null;
      return ok;
    },
    [id, setData, fail],
  );

  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const schedule = useCallback(() => {
    setSaveState("dirty");
    clearTimeout(timer.current);
    if (settings.autosave) timer.current = setTimeout(() => void flush(), 800);
  }, [settings.autosave, flush]);

  const autosave = useRef(settings.autosave);
  autosave.current = settings.autosave;
  useEffect(() => {
    const leave = (event: BeforeUnloadEvent) => {
      if (!dirtySegments.current.size && dirtyText.current === null) return;
      if (autosave.current) void flush(true);
      event.preventDefault();
    };
    window.addEventListener("beforeunload", leave);
    return () => {
      window.removeEventListener("beforeunload", leave);
      clearTimeout(timer.current);
      if (autosave.current) void flush(true);
    };
  }, [flush]);

  useEffect(() => {
    const save = (event: KeyboardEvent) => {
      if (event.ctrlKey && event.code === "KeyS") {
        event.preventDefault();
        void flush();
      }
    };
    window.addEventListener("keydown", save);
    return () => window.removeEventListener("keydown", save);
  }, [flush]);

  // Without autosave, moving to another page of the site must not drop the changes silently.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => {
    const unsaved = dirtySegments.current.size > 0 || dirtyText.current !== null;
    return unsaved && !autosave.current && currentLocation.pathname !== nextLocation.pathname;
  });
  const discard = () => {
    dirtySegments.current.clear();
    dirtyText.current = null;
    blocker.proceed?.();
  };

  // -- editing -----------------------------------------------------------------------------------

  const changeSegment = useCallback(
    (segmentId: number, change: { text?: string; reviewed?: boolean }) => {
      setData(
        (old) =>
          old && {
            ...old,
            segments: old.segments.map((s) =>
              s.id === segmentId ? { ...s, ...change, edited: change.text === undefined ? s.edited : change.text !== s.original_text } : s,
            ),
          },
      );
      dirtySegments.current.set(segmentId, { ...dirtySegments.current.get(segmentId), ...change });
      schedule();
    },
    [setData, schedule],
  );

  const changeText = (text: string) => {
    setFullText(text);
    dirtyText.current = text;
    schedule();
  };

  const show = async (next: "segments" | "text") => {
    if (next === view) return;
    if (!(await flush())) return;
    if (next === "text") setFullText(joinText(segmentsRef.current));
    setMatchIndex(0);
    setView(next);
  };

  // While a job writes the text, the running text view follows it.
  useEffect(() => {
    if (view === "text" && running) setFullText(joinText(segments));
  }, [view, running, segments]);

  const reset = async () => {
    const yes = await ask({
      title: "Bütün düzəlişlər geri qaytarılsın?",
      body: <p>Mətn proqramın ilk tanıdığı vəziyyətə qayıdacaq. Əl ilə etdiyiniz düzəlişlər silinəcək.</p>,
      confirm: "Geri qaytar",
      danger: true,
    });
    if (!yes) return;
    clearTimeout(timer.current);
    dirtySegments.current.clear();
    dirtyText.current = null;
    try {
      const result = await api<Saved>(`/recordings/${id}/reset`, { method: "POST" });
      setData((old) => old && { ...old, ...result, segments: result.segments! });
      setFullText(joinText(result.segments!));
      setSaveState("saved");
      toast("İlkin mətn bərpa edildi.");
    } catch (problem) {
      fail(problem);
    }
  };

  const copyAll = async () => {
    const text = (view === "text" ? fullText : joinText(segments)).replace(/[ \t]+/g, " ").trim();
    try {
      await navigator.clipboard.writeText(text);
      toast("Mətn kopyalandı.");
    } catch {
      toast("Kopyalamaq alınmadı. Mətni seçib Ctrl+C düymələrini basın.", "error");
    }
  };

  const remove = async () => {
    const yes = await ask({
      title: "Yazı silinsin?",
      body: <p>«{data?.filename}» faylı, onun transkripsiyası və bütün düzəlişləriniz proqramdan birdəfəlik silinəcək.</p>,
      confirm: "Sil",
      danger: true,
    });
    if (!yes) return;
    try {
      clearTimeout(timer.current);
      dirtySegments.current.clear();
      dirtyText.current = null;
      await api(`/recordings/${id}`, { method: "DELETE" });
      toast("Yazı silindi.");
      void reloadQueue();
      navigate("/tarixce", { replace: true });
    } catch (problem) {
      fail(problem);
    }
  };

  const cancelJob = useCancelJob();
  const cancel = async () => {
    await cancelJob(id, data!.filename, data!.status === "processing");
    await reload();
  };

  // -- playback ----------------------------------------------------------------------------------

  const activeRef = useRef<number | null>(null);
  const followRef = useRef(follow);
  followRef.current = follow;
  const onTime = useCallback((seconds: number, playing: boolean) => {
    const list = segmentsRef.current;
    let low = 0;
    let high = list.length - 1;
    let found = -1;
    while (low <= high) {
      const middle = (low + high) >> 1;
      if (list[middle].start <= seconds + 0.05) {
        found = middle;
        low = middle + 1;
      } else high = middle - 1;
    }
    const next = found >= 0 && seconds < list[found].end + 1.5 ? list[found].id : null;
    if (next === activeRef.current) return;
    activeRef.current = next;
    setActiveId(next);
    const typing = document.activeElement instanceof HTMLTextAreaElement;
    if (next !== null && playing && followRef.current && !typing) document.getElementById(`seg-${next}`)?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, []);
  const seek = useCallback((seconds: number) => player.current?.seek(seconds), []);

  // -- search ------------------------------------------------------------------------------------

  const settledQuery = useDebounced(query, 200);
  const deferredText = useDeferredValue(fullText);
  const matches = useMemo(() => {
    const list: { segmentId: number | null; range: Range }[] = [];
    if (!settledQuery.trim()) return list;
    if (view === "text") for (const range of findAll(deferredText, settledQuery)) list.push({ segmentId: null, range });
    else for (const s of segments) for (const range of findAll(s.text, settledQuery)) list.push({ segmentId: s.id, range });
    return list;
  }, [settledQuery, segments, view, deferredText]);
  const bySegment = useMemo(() => {
    const map = new Map<number, { ranges: Range[]; first: number }>();
    matches.forEach((m, i) => {
      if (m.segmentId === null) return;
      const entry = map.get(m.segmentId);
      if (entry) entry.ranges.push(m.range);
      else map.set(m.segmentId, { ranges: [m.range], first: i });
    });
    return map;
  }, [matches]);
  const current = matches.length ? matchIndex % matches.length : -1;
  useEffect(() => setMatchIndex(0), [settledQuery]);
  useEffect(() => {
    if (current >= 0) document.querySelector(".mark-current")?.scrollIntoView({ block: "center", behavior: "smooth" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current, settledQuery, view]);
  const step = (by: number) => matches.length && setMatchIndex((current + by + matches.length) % matches.length);

  const textMarks = useMemo<Mark[]>(
    () => (view === "text" && deferredText === fullText ? matches.map((m, i) => ({ ...m.range, kind: i === current ? "current" : "match" })) : []),
    [view, matches, current, deferredText, fullText],
  );

  // -- uncertain places --------------------------------------------------------------------------

  const threshold = data?.word_threshold ?? 0.85;
  const doubts = useMemo(
    () => segments.filter((s) => !s.reviewed && ((s.confidence !== "ok" && !s.edited) || uncertainWords(s, threshold).length > 0)),
    [segments, threshold],
  );
  const playerMarks = useMemo(
    () => doubts.map((s) => ({ start: s.start, end: s.end, kind: s.confidence === "unclear" ? ("unclear" as const) : ("uncertain" as const) })),
    [doubts],
  );
  const doubtPosition = useRef(-1);
  const nextDoubt = async () => {
    if (view === "text") await show("segments");
    const after = doubts.find((s) => s.start > doubtPosition.current) ?? doubts[0];
    if (!after) return;
    doubtPosition.current = after.start;
    seek(after.start);
    setTimeout(() => document.getElementById(`seg-${after.id}`)?.scrollIntoView({ block: "center", behavior: "smooth" }), 50);
  };

  if (error && (error as { status?: number }).status === 404) return <NotFound />;
  if (!data) return error ? <Notice kind="error">{error.message}</Notice> : <p className="empty">Yüklənir…</p>;

  const languages = new Set(segments.map((s) => s.language));
  const hasText = data.has_text && (segments.length > 0 || !running);
  const failedBefore = data.status === "done" && data.last_job && !data.last_job.is_active && data.last_job.status === "failed";
  const pace = data.processing_seconds && data.duration ? data.duration / data.processing_seconds : null;

  return (
    <>
      <header className="page-header transcript-header">
        <div>
          <button type="button" className="link-btn back" onClick={() => (window.history.state?.idx > 0 ? navigate(-1) : navigate("/tarixce"))}>
            <ArrowLeft aria-hidden /> Geri
          </button>
          <h1 className="file-title">{data.filename}</h1>
        </div>
        <div className="page-actions">
          {hasText && !running && (
            <>
              <Button icon={<Copy aria-hidden />} onClick={copyAll} disabled={!segments.length}>
                Mətni kopyala
              </Button>
              {segments.length > 0 && <ExportMenu id={id} before={flush} />}
            </>
          )}
          {(data.status === "queued" || data.status === "processing") && (
            <Button icon={<Square aria-hidden fill="currentColor" />} onClick={cancel}>
              Dayandır
            </Button>
          )}
          <IconButton label="Orijinal faylı yüklə" onClick={() => downloadOriginal(data)}>
            <FileDown aria-hidden />
          </IconButton>
          <IconButton label="Yazını sil" onClick={remove}>
            <Trash2 aria-hidden />
          </IconButton>
        </div>
      </header>

      {data.warning && <Notice kind="warning">{data.warning}</Notice>}
      {data.error && <Notice kind="error">{data.error}</Notice>}
      {failedBefore && <Notice kind="warning">Yenidən tanıma alınmadı, əvvəlki mətn saxlanılıb. Səbəb: {data.last_job!.error}</Notice>}

      {data.media_ready && <Player id={id} duration={data.duration} marks={playerMarks} onTime={onTime} handle={player} />}

      <div className="transcript-layout">
        <div className="transcript-main">
          {data.live && (
            <div className="card">
              <LiveProgress live={data.live} />
            </div>
          )}
          {data.status === "queued" && !data.live && <Notice>Yazı növbədədir. Əvvəlki işlər bitən kimi başlayacaq.</Notice>}
          {data.status === "preparing" && <Notice>Səs faylı hazırlanır…</Notice>}

          {!running && !data.has_text && data.media_ready && (
            <section className="card" aria-labelledby="start-title">
              <div className="card-head">
                <h2 id="start-title">Transkripsiya</h2>
              </div>
              <TranscribeForm recordingIds={[id]} onStarted={reload} />
            </section>
          )}

          {hasText && (
            <section className="card editor" aria-label="Transkripsiya mətni">
              <div className="editor-bar">
                <div className="segmented" role="group" aria-label="Görünüş">
                  <button type="button" aria-pressed={view === "segments"} onClick={() => show("segments")}>
                    Vaxt kodları ilə
                  </button>
                  <button type="button" aria-pressed={view === "text"} onClick={() => show("text")}>
                    Tam mətn
                  </button>
                </div>
                <div className="find">
                  <Search aria-hidden />
                  <input
                    type="search"
                    value={query}
                    placeholder="Mətndə axtar"
                    aria-label="Mətndə axtar"
                    onChange={(e) => setQuery(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") step(e.shiftKey ? -1 : 1);
                      if (e.key === "Escape") setQuery("");
                    }}
                  />
                  {settledQuery.trim() && (
                    <>
                      <span className="find-count" aria-live="polite">
                        {matches.length ? `${current + 1} / ${matches.length}` : "Tapılmadı"}
                      </span>
                      <IconButton label="Əvvəlki nəticə" disabled={!matches.length} onClick={() => step(-1)}>
                        <ChevronUp aria-hidden />
                      </IconButton>
                      <IconButton label="Növbəti nəticə" disabled={!matches.length} onClick={() => step(1)}>
                        <ChevronDown aria-hidden />
                      </IconButton>
                      <IconButton label="Axtarışı təmizlə" onClick={() => setQuery("")}>
                        <X aria-hidden />
                      </IconButton>
                    </>
                  )}
                </div>
                {!readOnly && (
                  <SaveIndicator state={saveState} manual={!settings.autosave} onSave={() => void flush()} />
                )}
              </div>

              {segments.length === 0 && !running && (
                <Notice kind="warning">Bu yazıda danışıq aşkar edilmədi. Mətni «Tam mətn» görünüşündə özünüz yaza bilərsiniz.</Notice>
              )}
              {view === "segments" ? (
                <ol className="segments">
                  {segments.map((s) => {
                    const found = bySegment.get(s.id);
                    return (
                      <SegmentRow
                        key={s.id}
                        segment={s}
                        threshold={threshold}
                        active={activeId === s.id}
                        matches={found?.ranges}
                        currentMatch={found && current >= found.first && current < found.first + found.ranges.length ? current - found.first : -1}
                        readOnly={readOnly}
                        showLanguage={languages.size > 1}
                        onSeek={seek}
                        onChange={changeSegment}
                      />
                    );
                  })}
                </ol>
              ) : (
                <HighlightTextarea
                  className="full-text"
                  value={fullText}
                  marks={textMarks}
                  readOnly={readOnly}
                  aria-label="Tam mətn"
                  placeholder="Mətn yoxdur"
                  onChange={(e) => changeText(e.target.value)}
                />
              )}
            </section>
          )}
        </div>

        <aside className="transcript-side" aria-label="Yazı haqqında">
          <dl className="facts">
            <div>
              <dt>Vəziyyət</dt>
              <dd>
                <StatusBadge status={data.status} />
              </dd>
            </div>
            <Fact label="Səsin müddəti" value={clock(data.duration)} />
            {hasText && !running && (
              <>
                <Fact label="Emal vaxtı" value={data.processing_seconds ? duration(data.processing_seconds) : "—"} hint={pace ? paceText(pace) : undefined} />
                <Fact label="Tanıma modeli" value={data.model_name || "—"} hint={data.device === "cuda" ? "GPU-da işləyib" : data.device ? "Prosessorda işləyib" : undefined} />
                <Fact
                  label="Dil"
                  value={languageName(data.detected_language)}
                  hint={data.language === "auto" ? (data.detected_probability && data.detected_probability < 1 ? `avtomatik, əminlik ${Math.round(data.detected_probability * 100)}%` : "avtomatik təyin edilib") : undefined}
                />
                <Fact label="Sözlər" value={integer(data.word_count)} />
              </>
            )}
            <Fact label="Yüklənib" value={dateTime(data.created_at)} />
            <Fact label="Fayl" value={`${data.filename.split(".").pop()!.toUpperCase()}, ${bytes(data.size_bytes)}`} />
          </dl>

          {hasText && !running && segments.length > 0 && (
            <div className="review">
              <h2>Yoxlama</h2>
              {doubts.length ? (
                <>
                  <p>
                    Proqramın əmin olmadığı <strong>{doubts.length}</strong> yer var. Onlar mətndə və dalğanın altında sarı ilə göstərilib.
                  </p>
                  <Button size="small" icon={<AlertCircle aria-hidden />} onClick={nextDoubt}>
                    Növbəti şübhəli yer
                  </Button>
                </>
              ) : (
                <p>Şübhəli kimi işarələnmiş yer qalmayıb.</p>
              )}
              <p className="muted small">İşarələnməmiş sözlərdə də səhv ola bilər. Vacib mətnləri səslə tutuşdurun.</p>
              <label className="check">
                <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
                Oxutma zamanı mətni izlə
              </label>
            </div>
          )}

          {data.has_text && !running && (
            <div className="side-actions">
              {data.edited && (
                <Button size="small" variant="ghost" icon={<ListRestart aria-hidden />} onClick={reset}>
                  Düzəlişləri geri qaytar
                </Button>
              )}
              <Button size="small" variant="ghost" icon={<RotateCcw aria-hidden />} onClick={() => setRetrying(true)}>
                Yenidən tanı
              </Button>
            </div>
          )}
        </aside>
      </div>

      {blocker.state === "blocked" && (
        <Dialog
          title="Dəyişikliklər saxlanılmayıb"
          onClose={() => blocker.reset()}
          footer={
            <>
              <Button onClick={discard}>Saxlamadan çıx</Button>
              <Button variant="primary" onClick={async () => ((await flush()) ? blocker.proceed() : blocker.reset())}>
                Saxla və çıx
              </Button>
            </>
          }
        >
          <p>Bu yazıda etdiyiniz son düzəlişlər hələ saxlanılmayıb.</p>
        </Dialog>
      )}

      {retrying && (
        <Dialog title="Yenidən tanı" onClose={() => setRetrying(false)} wide>
          <TranscribeForm
            recordingIds={[id]}
            replaces={data.status === "done"}
            onStarted={() => {
              setRetrying(false);
              void reload();
            }}
          />
        </Dialog>
      )}
    </>
  );
}

function paceText(pace: number): string {
  if (pace > 0.91 && pace < 1.1) return "təxminən səsin müddəti qədər";
  return pace > 1 ? `səsin müddətindən ${decimal(pace)} dəfə qısa` : `səsin müddətindən ${decimal(1 / pace)} dəfə uzun`;
}

function Fact({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>
        {value}
        {hint && <span className="muted small fact-hint">{hint}</span>}
      </dd>
    </div>
  );
}

function SaveIndicator({ state, manual, onSave }: { state: SaveState; manual: boolean; onSave: () => void }) {
  if ((manual && state === "dirty") || state === "error") {
    return (
      <Button size="small" variant="primary" icon={<Save aria-hidden />} onClick={onSave}>
        {state === "error" ? "Yenidən saxla" : "Yadda saxla"}
      </Button>
    );
  }
  return (
    <span className="save-state" role="status">
      {state === "saved" ? (
        <>
          <Check aria-hidden /> Yadda saxlanılıb
        </>
      ) : (
        "Yadda saxlanılır…"
      )}
    </span>
  );
}
