import { Square, X } from "lucide-react";
import { Link } from "react-router-dom";
import { api, type Live } from "../lib/api";
import { useApp } from "../lib/app";
import { about, clock, duration } from "../lib/format";
import { Button, Progress, StatusBadge, useFeedback } from "./ui";

export function stageText(live: Live): string {
  if (live.stage === "loading") return "Model yaddaşa yüklənir…";
  if (live.stage === "extracting") return "Səs hazırlanır…";
  const left = live.remaining === null ? "" : `, qalıb: ${about(live.remaining)}`;
  return `${Math.floor(live.progress * 100)}% – ${clock(live.position)} / ${clock(live.duration)}${left}`;
}

export function LiveProgress({ live }: { live: Live }) {
  return (
    <div className="live">
      <Progress value={live.stage === "transcribing" ? live.progress : null} label="Transkripsiyanın gedişi" />
      <p className="live-text">{stageText(live)}</p>
    </div>
  );
}

/** Asks, then stops a running job or takes a waiting one out of the queue. */
export function useCancelJob() {
  const { reloadQueue } = useApp();
  const { ask, fail, toast } = useFeedback();
  return async (recordingId: string, filename: string, running: boolean) => {
    const yes = await ask({
      title: running ? "Transkripsiya dayandırılsın?" : "Növbədən çıxarılsın?",
      body: <p>«{filename}» faylının özü silinməyəcək, sonra yenidən başlaya bilərsiniz.</p>,
      confirm: running ? "Dayandır" : "Növbədən çıxar",
      danger: true,
    });
    if (!yes) return;
    try {
      await api(`/recordings/${recordingId}/cancel`, { method: "POST" });
      toast(running ? "Transkripsiya dayandırıldı." : "Növbədən çıxarıldı.");
      await reloadQueue();
    } catch (error) {
      fail(error);
    }
  };
}

export function QueueCard() {
  const { queue } = useApp();
  const cancel = useCancelJob();

  const items = queue?.items ?? [];
  const preparing = queue?.preparing ?? [];
  return (
    <section className="card" aria-labelledby="queue-title">
      <div className="card-head">
        <h2 id="queue-title">Emal növbəsi</h2>
        {items.length > 0 && <span className="muted">Hamısı: {about(queue!.remaining_seconds)}</span>}
      </div>
      {items.length + preparing.length === 0 ? (
        <p className="empty">Növbə boşdur.</p>
      ) : (
        <ul className="rows">
          {items.map((item) => (
            <li key={item.recording_id} className="queue-row">
              <div className="queue-main">
                <Link to={`/yazi/${item.recording_id}`} className="file-name">
                  {item.filename}
                </Link>
                <p className="muted small">
                  {duration(item.duration)} · {item.model_name}
                </p>
                {item.live && <LiveProgress live={item.live} />}
              </div>
              {!item.live && <StatusBadge status="queued" />}
              <Button size="small" variant="ghost" icon={item.status === "processing" ? <Square aria-hidden fill="currentColor" /> : <X aria-hidden />} onClick={() => cancel(item.recording_id, item.filename, item.status === "processing")}>
                {item.status === "processing" ? "Dayandır" : "Çıxar"}
              </Button>
            </li>
          ))}
          {preparing.map((item) => (
            <li key={item.recording_id} className="queue-row">
              <div className="queue-main">
                <Link to={`/yazi/${item.recording_id}`} className="file-name">
                  {item.filename}
                </Link>
              </div>
              <StatusBadge status="preparing" />
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
