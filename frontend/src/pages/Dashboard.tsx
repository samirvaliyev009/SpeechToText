import { AudioLines, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { DayColumns } from "../components/charts";
import { QueueCard } from "../components/QueueCard";
import { Notice, PageHeader } from "../components/ui";
import type { DashboardData } from "../lib/api";
import { useApp } from "../lib/app";
import { clock, dateTime, decimal, duration, integer } from "../lib/format";
import { useApi, useTitle } from "../lib/hooks";

const RANGES = [7, 30, 90];

export function Dashboard() {
  useTitle("İdarə paneli");
  const [days, setDays] = useState(30);
  const { queue } = useApp();
  const { data, error, loading, reload } = useApi<DashboardData>(`/dashboard?days=${days}`);
  const navigate = useNavigate();

  // Refresh the figures whenever a job leaves the queue.
  const waiting = queue ? queue.items.length + queue.preparing.length : null;
  const previous = useRef(waiting);
  useEffect(() => {
    if (previous.current !== null && waiting !== previous.current) void reload();
    previous.current = waiting;
  }, [waiting, reload]);

  return (
    <>
      <PageHeader title="İdarə paneli">
        <Link to="/yeni" className="btn btn-primary btn-normal">
          <AudioLines aria-hidden />
          Yeni transkripsiya
        </Link>
      </PageHeader>
      {error && <Notice kind="error">{error.message}</Notice>}

      <dl className="stats">
        <div className="stat">
          <dt>Yüklənmiş yazılar</dt>
          <dd>{data ? integer(data.recordings) : "–"}</dd>
        </div>
        <div className="stat">
          <dt>Transkripsiya edilmiş</dt>
          <dd>{data ? integer(data.transcribed) : "–"}</dd>
        </div>
        <div className="stat">
          <dt>Ümumi səs müddəti</dt>
          <dd>{data ? duration(data.audio_seconds) : "–"}</dd>
        </div>
        <div className="stat">
          <dt>Tanınmış sözlər</dt>
          <dd>{data ? integer(data.words) : "–"}</dd>
        </div>
      </dl>

      <div className="two-columns">
        <QueueCard />
        <section className="card" aria-labelledby="recent-title">
          <div className="card-head">
            <h2 id="recent-title">Son transkripsiyalar</h2>
            <Link to="/tarixce">Hamısı</Link>
          </div>
          {data?.recent.length ? (
            <ul className="rows">
              {data.recent.map((r) => (
                <li key={r.id} className="recent-row">
                  <Link to={`/yazi/${r.id}`} className="file-name">
                    {r.filename}
                  </Link>
                  <span className="muted small">
                    {dateTime(r.transcribed_at!)} · {clock(r.duration)} · {integer(r.word_count)} söz
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="empty">
              {data ? (
                <>
                  Hələ transkripsiya yoxdur. <Link to="/yeni">İlk səs faylını əlavə edin</Link>.
                </>
              ) : (
                "Yüklənir…"
              )}
            </p>
          )}
        </section>
      </div>

      <div className="section-head">
        <h2>Fəaliyyət</h2>
        <div className="segmented" role="group" aria-label="Müddət">
          {RANGES.map((range) => (
            <button key={range} type="button" aria-pressed={days === range} onClick={() => setDays(range)}>
              {range} gün
            </button>
          ))}
        </div>
      </div>
      <div className={`two-columns ${loading && data ? "refreshing" : ""}`}>
        <DayColumns
          title="Emal olunan səs, dəqiqə"
          unit="dəqiqə"
          data={(data?.series ?? []).map((d) => ({ date: d.date, value: d.minutes }))}
          format={(v) => (v < 10 && v % 1 !== 0 ? decimal(v) : integer(v))}
        />
        <DayColumns
          title="Tanınmış sözlər"
          unit="söz"
          data={(data?.series ?? []).map((d) => ({ date: d.date, value: d.words }))}
          format={(v) => integer(v)}
        />
      </div>

      <section className="card" aria-labelledby="failed-title">
        <div className="card-head">
          <h2 id="failed-title">Alınmayan transkripsiyalar</h2>
        </div>
        {data?.failures.length ? (
          <ul className="rows">
            {data.failures.map((f) => (
              <li key={f.key} className="failure-row">
                <div>
                  <Link to={`/yazi/${f.recording_id}`} className="file-name">
                    {f.filename}
                  </Link>
                  <p className="failure-text">{f.error}</p>
                  <p className="muted small">
                    {dateTime(f.when)}
                    {f.model_name && ` · ${f.model_name}`}
                  </p>
                </div>
                {f.can_retry && (
                  <button type="button" className="btn btn-secondary btn-small" onClick={() => navigate(`/yazi/${f.recording_id}?yeniden=1`)}>
                    <RotateCcw aria-hidden />
                    Yenidən cəhd et
                  </button>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <p className="empty">Alınmayan transkripsiya yoxdur.</p>
        )}
      </section>
    </>
  );
}
