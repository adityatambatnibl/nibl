import { Link } from "react-router-dom";

// `to` (optional): the card becomes a link, e.g. "Open Tickets" opens the open tickets.
function DashboardCard({ title, count, to }) {
  const card = (
    <div className={`bg-white p-6 rounded-xl shadow ${to ? "hover:shadow-md hover:-translate-y-0.5 transition cursor-pointer" : ""}`}>
      <h3 className="text-gray-500">{title}</h3>
      <h1 className="text-4xl font-bold text-[#C51B17] mt-3">{count}</h1>
    </div>
  );
  return to ? <Link to={to} className="block">{card}</Link> : card;
}

export default DashboardCard;
