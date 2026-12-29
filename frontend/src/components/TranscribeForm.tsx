import { Play } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Link } from "react-router-dom";
import { api, type AudioMode, type Estimate, type Language } from "../lib/api";
import { useApp } from "../lib/app";
import { about, decimal, duration, LANGUAGES } from "../lib/format";
import { Button, Field, Notice, useFeedback } from "./ui";

export const AUDIO_MODES: Record<AudioMode, string> = {
  standard: "Standart",
  denoise: "Küyü azalt",
  off: "Dəyişmədən",
};

/** Options, requirements and the start button for one or more uploaded recordings. */
export function TranscribeForm({ recordingIds, onStarted, replaces }: { recordingIds: string[]; onStarted: () => void; replaces?: boolean }) {
  const { settings, models, reloadQueue } = useApp();
  const { ask, fail, toast } = useFeedback();
  const id = useId();
  const [language, setLanguage] = useState<Language>(settings.default_language);
  const [model, setModel] = useState(settings.model);
  const [audioMode, setAudioMode] = useState<AudioMode>(settings.audio_mode);
  const [vocabulary, setVocabulary] = useState(settings.vocabulary);
  const [estimate, setEstimate] = useState<Estimate | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const installed = models?.models.filter((m) => m.installed) ?? [];
  const selectedModel = model !== "auto" && !installed.some((m) => m.id === model) ? "auto" : model;
  const autoName = installed.find((m) => m.id === models?.auto)?.name;
  const key = recordingIds.join(",");

  useEffect(() => {
    if (!key) {
      setEstimate(null);
      setProblem(null);
      return;
    }
    let stale = false;
    const load = () =>
      api<Estimate>("/estimate", { body: { recording_ids: key.split(","), language, model: selectedModel, device: settings.device } }).then(
        (result) => {
          if (stale) return;
          setEstimate(result);
          setProblem(null);
        },
        (error: Error) => {
          if (stale) return;
          setEstimate(null);
          setProblem(error.message);
        },
      );
    void load();
    // The exact length is known a few seconds after the upload.
    const timer = setInterval(load, 5000);
    return () => {
      stale = true;
      clearInterval(timer);
    };
  }, [key, language, selectedModel, settings.device, models?.auto]);

  const start = async () => {
    if (!estimate) return;
    if (estimate.large) {
      const yes = await ask({
        title: "Böyük iş başladılsın?",
        confirm: "Başlat",
        body: (
          <>
            <p>
              {duration(estimate.audio_seconds)} səsin emalı {about(estimate.processing_seconds)} çəkəcək. Bu müddətdə kompüter yavaş işləyə bilər. Pəncərəni
              bağlaya bilərsiniz, emal davam edəcək.
            </p>
            {estimate.warnings.map((w) => (
              <Notice key={w} kind="warning">
                {w}
              </Notice>
            ))}
          </>
        ),
      });
      if (!yes) return;
    }
    if (replaces) {
      const yes = await ask({
        title: "Mövcud mətn əvəz edilsin?",
        confirm: "Yenidən tanı",
        danger: true,
        body: <p>Yeni transkripsiya bitəndə indiki mətn və bütün düzəlişləriniz silinəcək. O vaxta qədər köhnə mətn yerində qalır.</p>,
      });
      if (!yes) return;
    }
    setBusy(true);
    try {
      await api("/transcriptions", {
        body: { recording_ids: recordingIds, language, model: selectedModel, device: settings.device, audio_mode: audioMode, vocabulary },
      });
      toast(recordingIds.length > 1 ? `${recordingIds.length} yazı növbəyə əlavə edildi.` : "Transkripsiya başladıldı.");
      void reloadQueue();
      onStarted();
    } catch (error) {
      fail(error);
    } finally {
      setBusy(false);
    }
  };

  const needsMultilingual = estimate?.multilingual === false && language !== "az";

  return (
    <div className="transcribe-form">
      <div className="form-grid">
        <Field label="Yazının dili" htmlFor={`${id}-lang`}>
          <select id={`${id}-lang`} value={language} onChange={(e) => setLanguage(e.target.value as Language)}>
            {Object.entries(LANGUAGES).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Tanıma modeli" htmlFor={`${id}-model`}>
          <select id={`${id}-model`} value={selectedModel} onChange={(e) => setModel(e.target.value)}>
            <option value="auto">Avtomatik{autoName ? ` (${autoName})` : ""}</option>
            {installed.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Səsin emalı" htmlFor={`${id}-audio`}>
          <select id={`${id}-audio`} value={audioMode} onChange={(e) => setAudioMode(e.target.value as AudioMode)}>
            {Object.entries(AUDIO_MODES).map(([mode, name]) => (
              <option key={mode} value={mode}>
                {name}
              </option>
            ))}
          </select>
        </Field>
      </div>
      <Field
        label="Adlar və terminlər (istəyə bağlı)"
        htmlFor={`${id}-vocabulary`}
        hint="Yazıda keçən xüsusi adları və terminləri vergüllə ayırın. Proqram onları daha düzgün yazmağa çalışacaq."
      >
        <input
          id={`${id}-vocabulary`}
          value={vocabulary}
          maxLength={2000}
          placeholder="Məsələn: Nəriman Nərimanov, Sumqayıt, dividend"
          onChange={(e) => setVocabulary(e.target.value)}
        />
      </Field>

      {problem && (
        <Notice kind="error">
          {problem} <Link to="/parametrler#modeller">Parametrləri aç</Link>
        </Notice>
      )}
      {needsMultilingual && (
        <Notice kind="warning">
          {estimate.model_name} yalnız Azərbaycan dili üçün öyrədilib. Başqa dillər üçün «Azərbaycan Turbo» və ya çoxdilli Whisper modelini seçin.
        </Notice>
      )}

      {estimate && estimate.damaged.length > 0 && (
        <Notice kind="warning">Bu faylların bir hissəsi zədələnmiş ola bilər, yalnız oxuna bilən hissə tanınacaq: {estimate.damaged.join(", ")}</Notice>
      )}

      <div className="start-row">
        <Button variant="primary" icon={<Play aria-hidden />} busy={busy} disabled={!estimate} onClick={start}>
          Transkripsiyanı başlat
        </Button>
        {estimate && (
          <dl className="requirements">
            <div>
              <dt>Emal vaxtı</dt>
              <dd>
                {about(estimate.processing_seconds)}
                {!estimate.measured && <span className="muted"> (ilkin qiymət)</span>}
              </dd>
            </div>
            <div>
              <dt>Yaddaş</dt>
              <dd>
                {decimal(estimate.ram_needed_gb)} GB <span className="muted">/ {decimal(estimate.ram_free_gb)} GB boş</span>
              </dd>
            </div>
            <div>
              <dt>Qurğu</dt>
              <dd>{estimate.device === "cuda" ? "GPU" : "Prosessor (CPU)"}</dd>
            </div>
          </dl>
        )}
        {!recordingIds.length && <p className="muted">Əvvəlcə səs faylı əlavə edin.</p>}
      </div>
      {estimate && !estimate.large && estimate.warnings.map((w) => <Notice key={w} kind="warning">{w}</Notice>)}
    </div>
  );
}
