import { type ReactNode, useEffect, useId, useRef, useState } from "react";
import { shortDay } from "../lib/format";

export interface DayValue {
  date: string;
  value: number;
}

function niceMax(value: number): number {
  if (value <= 0) return 4;
  const power = 10 ** Math.floor(Math.log10(value));
  for (const step of [1, 2, 4, 5, 10]) if (value <= step * power) return Math.max(step * power, 4);
  return 10 * power;
}

/** Columns per day for one measure, with a tooltip and an equivalent table. */
export function DayColumns({ title, unit, data, format }: { title: string; unit: string; data: DayValue[]; format: (value: number) => string }) {
  const box = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(560);
  const [hover, setHover] = useState<number | null>(null);
  const [table, setTable] = useState(false);
  const id = useId();

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(260, entry.contentRect.width)));
    observer.observe(element);
    return () => observer.disconnect();
  }, [table]);

  const height = 200;
  const left = 44;
  const bottom = 24;
  const top = 18;
  const max = niceMax(Math.max(...data.map((d) => d.value)));
  const plotWidth = width - left;
  const plotHeight = height - bottom - top;
  const band = plotWidth / data.length;
  const bar = Math.min(24, Math.max(2, band - (band > 6 ? Math.max(2, band * 0.3) : 1)));
  const y = (value: number) => top + plotHeight * (1 - value / max);
  const labelEvery = Math.ceil(data.length / Math.max(2, Math.floor(plotWidth / 72)));
  const empty = data.every((d) => d.value === 0);
  const peak = empty ? -1 : data.reduce((best, d, i) => (d.value > data[best].value ? i : best), 0);

  let body: ReactNode;
  if (table) {
    const rows = data.filter((d) => d.value > 0).reverse();
    body = (
      <div className="chart-table" tabIndex={0}>
        <table>
          <thead>
            <tr>
              <th scope="col">Gün</th>
              <th scope="col" className="num">
                {unit}
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((d) => (
              <tr key={d.date}>
                <td>{shortDay(d.date)}</td>
                <td className="num">{format(d.value)}</td>
              </tr>
            ))}
            {!rows.length && (
              <tr>
                <td colSpan={2}>Bu müddətdə məlumat yoxdur.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    );
  } else {
    body = (
      <div className="chart-plot" ref={box} onPointerLeave={() => setHover(null)}>
        <svg width={width} height={height} role="img" aria-labelledby={id}>
          {(empty ? [0] : [0, 0.5, 1]).map((share) => (
            <g key={share}>
              <line x1={left} x2={width} y1={y(max * share)} y2={y(max * share)} className={share === 0 ? "axis" : "grid"} />
              <text x={left - 8} y={y(max * share)} dy="0.32em" textAnchor="end" className="tick">
                {format(max * share)}
              </text>
            </g>
          ))}
          {data.map((d, i) => {
            const x = left + band * i + (band - bar) / 2;
            const h = Math.max(d.value > 0 ? 2 : 0, plotHeight * (d.value / max));
            const r = Math.min(4, bar / 2, h);
            const y0 = top + plotHeight;
            return (
              <g key={d.date}>
                {h > 0 && (
                  <path
                    className={hover === i ? "column hovered" : "column"}
                    d={`M${x},${y0}V${y0 - h + r}Q${x},${y0 - h} ${x + r},${y0 - h}H${x + bar - r}Q${x + bar},${y0 - h} ${x + bar},${y0 - h + r}V${y0}Z`}
                  />
                )}
                {i === peak && hover === null && (
                  <text x={Math.min(Math.max(x + bar / 2, left + 16), width - 16)} y={y0 - h - 6} textAnchor="middle" className="peak">
                    {format(d.value)}
                  </text>
                )}
                {(data.length - 1 - i) % labelEvery === 0 && left + band * (i + 0.5) > left + 14 && (
                  <text x={Math.min(left + band * (i + 0.5), width - 22)} y={height - 6} textAnchor="middle" className="tick">
                    {shortDay(d.date)}
                  </text>
                )}
                <rect
                  x={left + band * i}
                  y={top}
                  width={band}
                  height={plotHeight}
                  fill="transparent"
                  onPointerEnter={() => setHover(i)}
                  onPointerDown={() => setHover(i)}
                />
              </g>
            );
          })}
        </svg>
        {empty && <p className="chart-empty">Bu müddətdə transkripsiya olmayıb.</p>}
        {hover !== null && (
          <div className="tooltip" style={{ left: Math.min(Math.max(left + band * (hover + 0.5), 60), width - 60), top: Math.max(y(data[hover].value) - 10, 44) }}>
            <strong>
              {format(data[hover].value)} {unit}
            </strong>
            <span>{shortDay(data[hover].date)}</span>
          </div>
        )}
      </div>
    );
  }

  return (
    <section className="card chart">
      <div className="card-head">
        <h2 id={id}>{title}</h2>
        <button type="button" className="link-btn" aria-pressed={table} onClick={() => setTable(!table)}>
          {table ? "Qrafik" : "Cədvəl"}
        </button>
      </div>
      {body}
    </section>
  );
}
