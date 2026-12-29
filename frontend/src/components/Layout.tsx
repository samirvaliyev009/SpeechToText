import { AudioLines, FileClock, LayoutDashboard, Settings2, ShieldCheck } from "lucide-react";
import { Link, NavLink, Outlet, ScrollRestoration } from "react-router-dom";
import { useApp } from "../lib/app";
import { Notice } from "./ui";

const NAV = [
  { to: "/", label: "İdarə paneli", icon: LayoutDashboard },
  { to: "/yeni", label: "Yeni transkripsiya", icon: AudioLines },
  { to: "/tarixce", label: "Tarixçə", icon: FileClock },
  { to: "/parametrler", label: "Parametrlər", icon: Settings2 },
];

export function Layout() {
  const { queue, models } = useApp();
  const active = queue?.items.length ?? 0;
  const noModel = models !== null && models.auto === null;
  return (
    <div className="shell">
      <a className="skip" href="#content">
        Məzmuna keç
      </a>
      <aside className="sidebar">
        <Link to="/" className="brand">
          <img src="/favicon.svg" alt="" width={32} height={32} />
          <span>
            Azərbaycan <br />
            Speech-to-Text
          </span>
        </Link>
        <nav aria-label="Əsas menyu">
          {NAV.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} end={to === "/"} className="nav-link">
              <Icon aria-hidden />
              <span>{label}</span>
              {to === "/" && active > 0 && (
                <span className="nav-count" aria-label={`Növbədə ${active} yazı`}>
                  {active}
                </span>
              )}
            </NavLink>
          ))}
        </nav>
        <p className="local-note">
          <ShieldCheck aria-hidden />
          Səs yazıları bu kompüterdən kənara göndərilmir.
        </p>
      </aside>
      <main id="content">
        {noModel && (
          <Notice kind="warning">
            Nitq tanıma modeli hələ quraşdırılmayıb. Transkripsiya üçün <Link to="/parametrler#modeller">Parametrlər səhifəsində model yükləyin</Link>.
          </Notice>
        )}
        <Outlet />
      </main>
      <ScrollRestoration />
    </div>
  );
}
