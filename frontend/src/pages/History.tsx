import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, FolderOpen, Search, Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { ExportMenu } from "../components/ExportMenu";
import { Button, IconButton, Notice, PageHeader, StatusBadge, useFeedback } from "../components/ui";
import { api, type Recording } from "../lib/api";
import { useApp } from "../lib/app";
import { clock, dateTime, integer } from "../lib/format";
import { useApi, useDebounced, useTitle } from "../lib/hooks";

const SIZE = 20;
type Sort = "created" | "name" | "duration";

const localDay = (day: string, plus = 0) => {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d + plus).toISOString();
};

export function History() {
  useTitle("Tarixçə");
  const { ask, fail, toast } = useFeedback();
  const { queue, reloadQueue } = useApp();
  // The filters live in the address, so that "back" returns to the same list.
  const [params, setParams] = useSearchParams();
  const get = (name: string, fallback = "") => params.get(name) ?? fallback;
  const [search, setSearch] = useState(get("axtar"));
  const settled = useDebounced(search, 300);
  const from = get("bas");
  const to = get("son");
  const status = get("status");
  const sort = get("sira", "created") as Sort;
  const order = get("istiqamet", sort === "name" ? "asc" : "desc");
  const page = Math.max(1, Number(get("sehife", "1")) || 1);

  const change = (changes: Record<string, string>, keepPage = false) =>
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        for (const [key, value] of Object.entries(changes)) value ? next.set(key, value) : next.delete(key);
        if (!keepPage) next.delete("sehife");
        return next;
      },
      { replace: true },
    );

  useEffect(() => {
    if (settled !== get("axtar")) change({ axtar: settled });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settled]);

  const path = useMemo(() => {
    const query = new URLSearchParams({ sort, order, page: String(page), size: String(SIZE) });
    if (get("axtar")) query.set("search", get("axtar"));
    if (from) query.set("date_from", localDay(from));
    if (to) query.set("date_to", localDay(to, 1));
    if (status) query.set("status", status);
    return `/recordings?${query}`;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [params]);

  const { data, error, loading, reload } = useApi<{ items: Recording[]; total: number }>(path, (d) =>
    d?.items.some((r) => ["queued", "processing", "preparing"].includes(r.status)) ? 3000 : null,
  );
  const waiting = queue ? queue.items.length + queue.preparing.length : 0;
  useEffect(() => {
    void reload();
  }, [waiting, reload]);

  const pages = Math.max(1, Math.ceil((data?.total ?? 0) / SIZE));
  useEffect(() => {
    if (data && page > pages) change({ sehife: pages > 1 ? String(pages) : "" }, true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, page, pages]);

  const remove = async (r: Recording) => {
    const yes = await ask({
      title: "Yazı silinsin?",
      body: (
        <p>
          «{r.filename}» faylı, onun transkripsiyası və bütün düzəlişləriniz proqramdan birdəfəlik silinəcək.
        </p>
      ),
      confirm: "Sil",
      danger: true,
    });
    if (!yes) return;
    try {
      await api(`/recordings/${r.id}`, { method: "DELETE" });
      toast("Yazı silindi.");
      await Promise.all([reload(), reloadQueue()]);
    } catch (problem) {
      fail(problem);
    }
  };

  const header = (key: Sort, label: string, className = "") => {
    const active = sort === key;
    const next = active ? (order === "asc" ? "desc" : "asc") : key === "name" ? "asc" : "desc";
    return (
      <th scope="col" className={className} aria-sort={active ? (order === "asc" ? "ascending" : "descending") : undefined}>
        <button type="button" onClick={() => change({ sira: key, istiqamet: next })}>
          {label}
          {active && (order === "asc" ? <ArrowUp aria-hidden /> : <ArrowDown aria-hidden />)}
        </button>
      </th>
    );
  };

  const filtered = Boolean(get("axtar") || from || to || status);
  return (
    <>
      <PageHeader title="Tarixçə" />
      <div className="filters">
        <label className="search-box">
          <Search aria-hidden />
          <input type="search" value={search} placeholder="Fayl adında və mətndə axtar" aria-label="Axtarış" onChange={(e) => setSearch(e.target.value)} />
        </label>
        <label>
          <span>Başlanğıc</span>
          <input type="date" value={from} max={to || undefined} onChange={(e) => change({ bas: e.target.value })} />
        </label>
        <label>
          <span>Son</span>
          <input type="date" value={to} min={from || undefined} onChange={(e) => change({ son: e.target.value })} />
        </label>
        <label>
          <span>Vəziyyət</span>
          <select value={status} onChange={(e) => change({ status: e.target.value })}>
            <option value="">Hamısı</option>
            <option value="done">Hazırdır</option>
            <option value="active">Emal olunur</option>
            <option value="ready">Başlanmayıb</option>
            <option value="failed">Alınmadı</option>
          </select>
        </label>
        {filtered && (
          <Button
            variant="ghost"
            onClick={() => {
              setSearch("");
              setParams({}, { replace: true });
            }}
          >
            Süzgəci təmizlə
          </Button>
        )}
      </div>
      {error && <Notice kind="error">{error.message}</Notice>}

      <div className={`card table-card ${loading && data ? "refreshing" : ""}`}>
        {data && data.items.length > 0 && (
          <table className="history">
            <thead>
              <tr>
                {header("name", "Fayl")}
                {header("created", "Yüklənib")}
                {header("duration", "Müddət", "num")}
                <th scope="col" className="num">
                  Sözlər
                </th>
                <th scope="col">Vəziyyət</th>
                <th scope="col">
                  <span className="visually-hidden">Əməliyyatlar</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((r) => (
                <tr key={r.id}>
                  <td className="cell-name">
                    <Link to={`/yazi/${r.id}`} className="file-name" title={r.filename}>
                      {r.filename}
                    </Link>
                  </td>
                  <td data-label="Yüklənib">{dateTime(r.created_at)}</td>
                  <td data-label="Müddət" className="num">
                    {clock(r.duration)}
                  </td>
                  <td data-label="Sözlər" className="num">
                    {r.has_text ? integer(r.word_count) : "—"}
                  </td>
                  <td data-label="Vəziyyət">
                    <StatusBadge status={r.status} />
                  </td>
                  <td className="cell-actions">
                    {r.has_text && r.status !== "processing" && <ExportMenu id={r.id} compact />}
                    <Link to={`/yazi/${r.id}`} className="icon-btn" aria-label={`${r.filename}: aç`} title="Aç">
                      <FolderOpen aria-hidden />
                    </Link>
                    <IconButton label="Sil" onClick={() => remove(r)}>
                      <Trash2 aria-hidden />
                    </IconButton>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {data && data.items.length === 0 && (
          <p className="empty">
            {filtered ? (
              "Bu şərtlərə uyğun yazı tapılmadı."
            ) : (
              <>
                Hələ yazı yoxdur. <Link to="/yeni">Səs faylı əlavə edin</Link>.
              </>
            )}
          </p>
        )}
        {!data && !error && <p className="empty">Yüklənir…</p>}
      </div>

      {data && data.total > 0 && (
        <div className="pager">
          <span className="muted">Cəmi: {integer(data.total)}</span>
          {pages > 1 && (
            <div>
              <IconButton label="Əvvəlki səhifə" disabled={page <= 1} onClick={() => change({ sehife: String(page - 1) }, true)}>
                <ChevronLeft aria-hidden />
              </IconButton>
              <span>
                {page} / {pages}
              </span>
              <IconButton label="Növbəti səhifə" disabled={page >= pages} onClick={() => change({ sehife: String(page + 1) }, true)}>
                <ChevronRight aria-hidden />
              </IconButton>
            </div>
          )}
        </div>
      )}
    </>
  );
}
