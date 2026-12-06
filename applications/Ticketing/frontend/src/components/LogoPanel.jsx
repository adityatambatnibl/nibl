// NRB logo panel - same look as Drawing Control and NPD: a compact white panel that
// fits the logo (48px high), left-aligned, with the periodic light sheen.
import { Link } from "react-router-dom";

export default function LogoPanel({ to }) {
  const body = (
    <>
      <img
        src={`${import.meta.env.BASE_URL}nrb-logo.jpg`}
        alt="NRB Industrial Bearings"
        className="h-12 w-auto select-none"
        draggable="false"
      />
      <span
        className="absolute inset-0 w-1/2 h-full pointer-events-none bg-gradient-to-r from-transparent via-white/70 to-transparent animate-wave-light"
        aria-hidden="true"
      />
    </>
  );
  const cls =
    "relative inline-flex overflow-hidden rounded-lg bg-white px-2 py-1.5 shadow-lg shadow-black/25 ring-1 ring-white/40 transition-transform duration-300 hover:scale-[1.03]";
  return (
    <div className="-mx-4 -mt-4 mb-5 border-b border-white/[0.14] px-5 py-5">
      {to ? <Link to={to} title="Dashboard" className={cls}>{body}</Link> : <div className={cls}>{body}</div>}
    </div>
  );
}
