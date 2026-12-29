import { Cpu, Download, Power, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { AUDIO_MODES } from "../components/TranscribeForm";
import { Button, Dialog, Field, IconButton, Notice, PageHeader, Progress, Switch, useFeedback } from "../components/ui";
import { api, type AudioMode, type Device, type ExportFormat, type Language, type Model, type Settings } from "../lib/api";
import { useApp } from "../lib/app";
import { bytes, decimal, FORMATS, LANGUAGES } from "../lib/format";
import { useTitle } from "../lib/hooks";

const AUDIO_HINTS: Record<AudioMode, string> = {
  standard: "Aşağı tezlikli uğultunu silir və zəif səsi gücləndirir. Əksər yazılar üçün ən yaxşı seçimdir.",
  denoise: "Ventilyator, küçə və xışıltı kimi daimi küyü də azaldır. Yalnız küylü yazılarda istifadə edin, təmiz səsə zərər verə bilər.",
  off: "Səs olduğu kimi tanınır.",
};

export function SettingsPage() {
  useTitle("Parametrlər");
  const { settings, saveSettings, system, models, reloadModels, reloadSystem } = useApp();
  const { ask, fail, toast } = useFeedback();
  const location = useLocation();
  const [maxUpload, setMaxUpload] = useState(String(settings.max_upload_mb));
  const [vocabulary, setVocabulary] = useState(settings.vocabulary);
  const [stopped, setStopped] = useState(false);

  useEffect(() => {
    void reloadSystem();
    if (location.hash === "#modeller") document.getElementById("modeller")?.scrollIntoView();
  }, [location.hash, reloadSystem]);

  const save = async (changes: Partial<Settings>) => {
    try {
      await saveSettings(changes);
      toast("Parametr yadda saxlanıldı.");
      return true;
    } catch (error) {
      fail(error);
      return false;
    }
  };

  const saveMaxUpload = async () => {
    const value = Math.round(Number(maxUpload));
    if (value === settings.max_upload_mb) return setMaxUpload(String(value));
    if (!Number.isFinite(value) || value < 1 || value > 51200) {
      toast("Limit 1 ilə 51 200 MB arasında olmalıdır.", "error");
      return setMaxUpload(String(settings.max_upload_mb));
    }
    if (await save({ max_upload_mb: value })) setMaxUpload(String(value));
  };

  const download = async (model: Model) => {
    try {
      await api(`/models/${model.id}/download`, { method: "POST" });
      await reloadModels();
    } catch (error) {
      fail(error);
    }
  };
  const cancelDownload = async (model: Model) => {
    try {
      await api(`/models/${model.id}/cancel`, { method: "POST" });
      toast("Yükləmə dayandırıldı. Sonra qaldığı yerdən davam edə bilərsiniz.", "info");
      setTimeout(reloadModels, 700);
    } catch (error) {
      fail(error);
    }
  };
  const removeModel = async (model: Model) => {
    const yes = await ask({
      title: "Model silinsin?",
      body: <p>«{model.name}» diskdən silinəcək. Lazım olsa, yenidən yükləmək üçün internet tələb olunacaq.</p>,
      confirm: "Sil",
      danger: true,
    });
    if (!yes) return;
    try {
      await api(`/models/${model.id}`, { method: "DELETE" });
      if (settings.model === model.id) await saveSettings({ model: "auto" });
      toast("Model silindi.");
      await reloadModels();
    } catch (error) {
      fail(error);
    }
  };

  const stopServer = async () => {
    const yes = await ask({
      title: "Proqram dayandırılsın?",
      body: <p>Yarımçıq işlər itmir: proqramı yenidən başladanda qaldığı yerdən davam edəcək.</p>,
      confirm: "Dayandır",
      danger: true,
    });
    if (!yes) return;
    try {
      await api("/system/shutdown", { method: "POST" });
      setStopped(true);
    } catch (error) {
      fail(error);
    }
  };

  const hw = system?.hardware;
  const installed = models?.models.filter((m) => m.installed) ?? [];
  const autoName = models?.models.find((m) => m.id === models.auto)?.name;

  return (
    <>
      <PageHeader title="Parametrlər" lead="Dəyişikliklər dərhal yadda saxlanılır." />

      <section className="card settings" aria-labelledby="set-recognition">
        <h2 id="set-recognition">Nitq tanıma</h2>
        <Field label="Standart dil" htmlFor="language">
          <select id="language" value={settings.default_language} onChange={(e) => save({ default_language: e.target.value as Language })}>
            {Object.entries(LANGUAGES).map(([code, name]) => (
              <option key={code} value={code}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Tanıma modeli" htmlFor="model" hint="«Avtomatik» kompüterinizə uyğun ən dəqiq quraşdırılmış modeli seçir.">
          <select id="model" value={settings.model} onChange={(e) => save({ model: e.target.value })}>
            <option value="auto">Avtomatik{autoName ? ` (${autoName})` : ""}</option>
            {installed.map((m) => (
              <option key={m.id} value={m.id}>
                {m.name}
              </option>
            ))}
            {settings.model !== "auto" && !installed.some((m) => m.id === settings.model) && <option value={settings.model}>{settings.model} (quraşdırılmayıb)</option>}
          </select>
        </Field>
        <Field
          label="Hesablama qurğusu"
          htmlFor="device"
          hint={
            hw?.gpu_usable
              ? `${hw.gpu_name} (${decimal(hw.vram_gb)} GB) istifadəyə hazırdır.`
              : (hw?.gpu_note ?? "Uyğun NVIDIA GPU tapılmadı, işlər prosessorda görülür.")
          }
        >
          <select id="device" value={settings.device} onChange={(e) => save({ device: e.target.value as Device })}>
            <option value="auto">Avtomatik</option>
            <option value="cpu">Prosessor (CPU)</option>
            <option value="cuda" disabled={!hw?.gpu_usable && settings.device !== "cuda"}>
              NVIDIA GPU{hw && !hw.gpu_usable ? " (mövcud deyil)" : ""}
            </option>
          </select>
        </Field>
        <Field label="Adlar və terminlər" htmlFor="vocabulary" hint="Yazılarınızda tez-tez keçən adları vergüllə ayırın. Hər yeni transkripsiyada istifadə olunacaq.">
          <textarea id="vocabulary" rows={2} maxLength={2000} value={vocabulary} onChange={(e) => setVocabulary(e.target.value)} onBlur={() => vocabulary !== settings.vocabulary && save({ vocabulary })} />
        </Field>
      </section>

      <section className="card settings" id="modeller" aria-labelledby="set-models">
        <h2 id="set-models">Modellər</h2>
        <p className="muted">Model bir dəfə yüklənir, sonra internetsiz işləyir. Səhv faizi 921 cümləlik FLEURS Azərbaycan dili testinin nəticəsidir: az olan yaxşıdır.</p>
        {system?.gpu_error && <Notice kind="warning">GPU ilə işləmək alınmadı, prosessor istifadə olunur. Səbəb: {system.gpu_error}</Notice>}
        <ul className="rows">
          {models?.models.map((m) => (
            <ModelRow key={m.id} model={m} recommended={models.recommended === m.id} onDownload={() => download(m)} onCancel={() => cancelDownload(m)} onRemove={() => removeModel(m)} />
          ))}
        </ul>
      </section>

      <section className="card settings" aria-labelledby="set-audio">
        <h2 id="set-audio">Səs keyfiyyəti</h2>
        <Field label="Tanımadan əvvəl səsin emalı" htmlFor="audio" hint={AUDIO_HINTS[settings.audio_mode]}>
          <select id="audio" value={settings.audio_mode} onChange={(e) => save({ audio_mode: e.target.value as AudioMode })}>
            {Object.entries(AUDIO_MODES).map(([mode, name]) => (
              <option key={mode} value={mode}>
                {name}
              </option>
            ))}
          </select>
        </Field>
        <Field label="Pleyerdə səsin keyfiyyəti" htmlFor="bitrate" hint="Pleyer üçün ayrıca nüsxə hazırlanır, orijinal fayl dəyişmir. Yeni yüklənən fayllara aiddir.">
          <select id="bitrate" value={settings.playback_bitrate} onChange={(e) => save({ playback_bitrate: Number(e.target.value) as Settings["playback_bitrate"] })}>
            <option value={64}>64 kbit/s, az yer tutur</option>
            <option value={96}>96 kbit/s</option>
            <option value={128}>128 kbit/s</option>
            <option value={192}>192 kbit/s, ən yaxşı</option>
          </select>
        </Field>
        <Field label="Bir faylın ən böyük ölçüsü, MB" htmlFor="max-upload">
          <input id="max-upload" type="number" min={1} max={51200} value={maxUpload} onChange={(e) => setMaxUpload(e.target.value)} onBlur={saveMaxUpload} onKeyDown={(e) => e.key === "Enter" && saveMaxUpload()} />
        </Field>
      </section>

      <section className="card settings" aria-labelledby="set-text">
        <h2 id="set-text">Mətn və ixrac</h2>
        <Field label="Standart yükləmə formatı" htmlFor="format">
          <select id="format" value={settings.export_format} onChange={(e) => save({ export_format: e.target.value as ExportFormat })}>
            {Object.entries(FORMATS).map(([key, f]) => (
              <option key={key} value={key}>
                {f.label} – {f.hint}
              </option>
            ))}
          </select>
        </Field>
        <Switch checked={settings.export_timestamps} onChange={(v) => save({ export_timestamps: v })} label="TXT, DOCX və PDF fayllarına vaxt kodları əlavə et" />
        <Switch checked={settings.autosave} onChange={(v) => save({ autosave: v })} label="Mətndəki düzəlişləri avtomatik yadda saxla" />
      </section>

      <section className="card settings" aria-labelledby="set-system">
        <h2 id="set-system">Kompüter və proqram</h2>
        {system && hw && (
          <dl className="facts wide">
            <Row label="Prosessor" value={`${hw.cpu_name}, ${hw.physical_cores} nüvə`} />
            <Row label="Operativ yaddaş" value={`${decimal(hw.ram_gb)} GB`} />
            <Row label="GPU" value={hw.gpu_name ? `${hw.gpu_name}, ${decimal(hw.vram_gb)} GB` : "NVIDIA GPU yoxdur"} />
            <Row label="Diskdə boş yer" value={`${decimal(system.disk_free_gb)} GB`} />
            <Row label="Məlumat bazası" value={system.database} />
            <Row label="Məlumatların yeri" value={system.data_dir} />
            <Row label="Versiya" value={`${system.version} (FFmpeg ${system.ffmpeg ?? "tapılmadı"})`} />
          </dl>
        )}
        <div>
          <Button icon={<Power aria-hidden />} onClick={stopServer}>
            Proqramı dayandır
          </Button>
        </div>
      </section>

      {stopped && (
        <Dialog title="Proqram dayandırıldı" onClose={() => window.location.reload()}>
          <p>Bu səhifəni bağlaya bilərsiniz. Yenidən işə salmaq üçün start.bat faylını açın.</p>
        </Dialog>
      )}
    </>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}

function ModelRow({ model, recommended, onDownload, onCancel, onRemove }: { model: Model; recommended: boolean; onDownload: () => void; onCancel: () => void; onRemove: () => void }) {
  const state = model.download;
  const active = state?.status === "downloading" || state?.status === "installing";
  return (
    <li className="model-row">
      <Cpu aria-hidden />
      <div className="model-main">
        <p className="model-name">
          {model.name}
          {recommended && <span className="tag">Bu kompüter üçün tövsiyə olunur</span>}
          {model.installed && <span className="tag tag-ok">Quraşdırılıb</span>}
        </p>
        <p className="model-text">{model.description}</p>
        {!model.custom && (
          <p className="muted small">
            Səhv sözlər: {decimal(model.wer_az!)}% · Diskdə {decimal(model.disk_gb!)} GB · Yaddaş {decimal(model.ram_gb!)} GB
          </p>
        )}
        {active && (
          <div className="live">
            <Progress value={state.status === "installing" ? null : state.done_bytes / state.total_bytes} label={`${model.name} yüklənir`} />
            <p className="live-text">
              {state.status === "installing" ? "Quraşdırılır…" : `${bytes(state.done_bytes)} / ${bytes(state.total_bytes)} (${Math.floor((state.done_bytes / state.total_bytes) * 100)}%)`}
            </p>
          </div>
        )}
        {state?.status === "failed" && !model.installed && <Notice kind="error">{state.error}</Notice>}
      </div>
      {active ? (
        <Button size="small" icon={<X aria-hidden />} onClick={onCancel} disabled={state.status === "installing"}>
          Dayandır
        </Button>
      ) : model.installed ? (
        !model.custom && (
          <IconButton label={`${model.name}: sil`} onClick={onRemove}>
            <Trash2 aria-hidden />
          </IconButton>
        )
      ) : (
        <Button size="small" icon={<Download aria-hidden />} onClick={onDownload}>
          Yüklə ({bytes(model.download_bytes)})
        </Button>
      )}
    </li>
  );
}
