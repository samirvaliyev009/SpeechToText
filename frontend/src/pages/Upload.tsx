import { FileAudio, Trash2, UploadCloud, X } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { QueueCard } from "../components/QueueCard";
import { TranscribeForm } from "../components/TranscribeForm";
import { IconButton, PageHeader, Progress, useFeedback } from "../components/ui";
import { api } from "../lib/api";
import { type UploadItem, useApp } from "../lib/app";
import { bytes, clock, integer } from "../lib/format";
import { useTitle } from "../lib/hooks";

function UploadRow({ item, onRemove }: { item: UploadItem; onRemove: () => void }) {
  const running = item.status === "uploading" || item.status === "checking" || item.status === "waiting";
  const state = {
    waiting: "Növbə gözləyir",
    uploading: `Yüklənir: ${Math.floor(item.progress * 100)}%`,
    checking: "Fayl yoxlanılır…",
    uploaded: "Başlamağa hazırdır",
    error: item.error ?? "Yükləmə alınmadı.",
  }[item.status];
  return (
    <li className={`upload-row upload-${item.status}`}>
      <FileAudio aria-hidden />
      <div className="upload-main">
        <span className="file-name">{item.file.name}</span>
        <span className="muted small">
          {bytes(item.file.size)}
          {item.duration ? ` · ${clock(item.duration)}` : ""}
        </span>
        {running && <Progress value={item.status === "uploading" ? item.progress : item.status === "checking" ? null : 0} label={`${item.file.name} yüklənir`} />}
      </div>
      <span className="upload-state" role={item.status === "error" ? "alert" : undefined}>
        {state}
      </span>
      <IconButton label={running ? "Yükləməni ləğv et" : item.recording ? "Faylı sil" : "Siyahıdan çıxar"} onClick={onRemove}>
        {item.recording ? <Trash2 aria-hidden /> : <X aria-hidden />}
      </IconButton>
    </li>
  );
}

export function Upload() {
  useTitle("Yeni transkripsiya");
  const { uploads, addFiles, removeUpload, clearUploads, settings } = useApp();
  const { ask, fail } = useFeedback();
  const navigate = useNavigate();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const depth = useRef(0);

  const ready = uploads.filter((u) => u.recording).map((u) => u.recording!.id);
  const busy = uploads.some((u) => u.status === "uploading" || u.status === "waiting" || u.status === "checking");

  const drop = (event: DragEvent) => {
    event.preventDefault();
    depth.current = 0;
    setDragging(false);
    addFiles([...event.dataTransfer.files]);
  };

  const remove = async (item: UploadItem) => {
    if (item.recording) {
      const yes = await ask({
        title: "Fayl silinsin?",
        body: <p>«{item.file.name}» proqramdan silinəcək. Kompüterinizdəki əsl fayla toxunulmur.</p>,
        confirm: "Sil",
        danger: true,
      });
      if (!yes) return;
      try {
        await api(`/recordings/${item.recording.id}`, { method: "DELETE" });
      } catch (error) {
        fail(error);
        return;
      }
    }
    removeUpload(item.key);
  };

  const started = () => {
    const single = ready.length === 1 && !busy;
    clearUploads(ready);
    if (single) navigate(`/yazi/${ready[0]}`);
  };

  return (
    <>
      <PageHeader title="Yeni transkripsiya" lead="Səs fayllarını əlavə edin, dili seçin və başladın. Orijinal fayllar dəyişdirilmədən saxlanılır." />
      <div
        className={dragging ? "dropzone dragging" : "dropzone"}
        onDragEnter={(e) => {
          e.preventDefault();
          depth.current++;
          setDragging(true);
        }}
        onDragLeave={() => --depth.current <= 0 && setDragging(false)}
        onDragOver={(e) => e.preventDefault()}
        onDrop={drop}
      >
        <UploadCloud aria-hidden />
        <p className="dropzone-title">{dragging ? "Faylları buraxın" : "Səs fayllarını bura sürükləyin"}</p>
        <button type="button" className="btn btn-primary btn-normal" onClick={() => input.current?.click()}>
          Fayl seç
        </button>
        <p className="muted small">MP3, WAV, M4A, AAC, FLAC, OGG, MP4 · bir fayl ən çox {integer(settings.max_upload_mb)} MB</p>
        <input
          ref={input}
          type="file"
          multiple
          hidden
          accept=".mp3,.wav,.m4a,.aac,.flac,.ogg,.mp4"
          aria-label="Səs faylları"
          onChange={(e) => {
            addFiles([...(e.target.files ?? [])]);
            e.target.value = "";
          }}
        />
      </div>

      {uploads.length > 0 && (
        <section className="card" aria-labelledby="files-title">
          <div className="card-head">
            <h2 id="files-title">Fayllar</h2>
            <span className="muted">{ready.length ? `${ready.length} fayl hazırdır` : ""}</span>
          </div>
          <ul className="rows">
            {uploads.map((item) => (
              <UploadRow key={item.key} item={item} onRemove={() => remove(item)} />
            ))}
          </ul>
        </section>
      )}

      <section className="card" aria-labelledby="options-title">
        <div className="card-head">
          <h2 id="options-title">Transkripsiya seçimləri</h2>
          <Link to="/parametrler">Standart seçimləri dəyiş</Link>
        </div>
        <TranscribeForm recordingIds={ready} onStarted={started} />
      </section>
      <QueueCard />
    </>
  );
}
