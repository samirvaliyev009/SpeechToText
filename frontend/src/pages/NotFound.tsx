import { Link } from "react-router-dom";
import { PageHeader } from "../components/ui";
import { useTitle } from "../lib/hooks";

export function NotFound() {
  useTitle("Səhifə tapılmadı");
  return (
    <>
      <PageHeader title="Səhifə tapılmadı" lead="Ünvan səhvdir və ya yazı silinib." />
      <Link className="btn btn-primary btn-normal" to="/">
        İdarə panelinə qayıt
      </Link>
    </>
  );
}
