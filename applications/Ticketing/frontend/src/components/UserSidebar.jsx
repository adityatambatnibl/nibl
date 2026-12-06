import { logout } from "../session";
import LogoPanel from "./LogoPanel";
import {
  FaHome,
  FaPlusCircle,
  FaTicketAlt,
  FaUser,
  FaSignOutAlt,
} from "react-icons/fa";
import { Link, useLocation } from "react-router-dom";

function UserSidebar() {
  const location = useLocation();


  const navLinks = [
    {
      path: "/user/dashboard",
      name: "DASHBOARD",
      icon: <FaHome className="text-sm" />,
    },
    {
      path: "/user/create-ticket",
      name: "CREATE TICKET",
      icon: <FaPlusCircle className="text-sm" />,
    },
    {
      path: "/user/tickets",
      name: "MY TICKETS",
      icon: <FaTicketAlt className="text-sm" />,
    },
    {
      path: "/user/profile",
      name: "PROFILE",
      icon: <FaUser className="text-sm" />,
    },
  ];

  return (
    <div className="w-64 min-w-[16rem] max-w-[16rem] h-screen shrink-0 flex flex-col justify-between bg-[#9B1317] text-white select-none shadow-xl">
      <div className="p-4">
        <LogoPanel to="/user/dashboard" />

        {/* Section Header */}
        <div className="px-3 pb-2 pt-1">
          <span className="text-[10px] font-bold uppercase tracking-wider text-red-200/60">
            USER WORKSPACE
          </span>
        </div>

        {/* Navigation Links */}
        <nav className="space-y-1.5">
          {navLinks.map((item) => {
            const isActive =
              location.pathname.toLowerCase() === item.path.toLowerCase();

            return (
              <Link
                key={item.path}
                to={item.path}
                className={`flex items-center gap-3 px-3.5 py-2.5 rounded-lg text-xs font-bold tracking-wide transition ${
                  isActive
                    ? "bg-[#800f13] border border-white/20 text-white shadow-inner"
                    : "text-white/80 hover:bg-white/10 hover:text-white"
                }`}
              >
                <span className="w-4 flex items-center justify-center">
                  {item.icon}
                </span>
                <span>{item.name}</span>
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Footer Area with Clean Logout */}
      <div className="p-4 border-t border-red-900/40">
        <button
          onClick={logout}
          className="w-full flex items-center justify-center gap-2 bg-[#800f13] hover:bg-black/20 border border-white/10 text-white text-xs font-bold py-2.5 rounded-lg transition"
        >
          <FaSignOutAlt />
          <span>LOG OUT</span>
        </button>

        <div className="text-center mt-3 text-[10px] font-bold tracking-wider text-red-200/40 uppercase">
          EMPLOYEE PORTAL
        </div>
      </div>
    </div>
  );
}

export default UserSidebar;