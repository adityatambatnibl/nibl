import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { homeFor, me } from "./session";

import AdminDashboard from "./pages/admin/AdminDashboard";
import Users from "./pages/admin/Users";
import Engineers from "./pages/admin/Engineers";
import Tickets from "./pages/admin/Tickets";
import AdminProfile from "./pages/admin/AdminProfile";
import Reports from "./pages/admin/Reports";

import EngineerDashboard from "./pages/engineer/EngineerDashboard";
import AssignedTickets from "./pages/engineer/AssignedTickets";
import EngineerProfile from "./pages/engineer/EngineerProfile";

import UserDashboard from "./pages/user/UserDashboard";
import CreateTicket from "./pages/user/CreateTicket";
import UserProfile from "./pages/user/UserProfile";
import MyTickets from "./pages/user/MyTickets";

// Sign-in is done by the NIBL portal; main.jsx has already loaded who you are.
// The backend checks the role on every call; this only keeps people on their own screens.
function Only({ roles, children }) {
  const role = me("role");
  return roles.includes(role) ? children : <Navigate to={homeFor(role)} replace />;
}

function App() {
  const home = homeFor(me("role"));
  const admin = (el) => <Only roles={["ADMIN"]}>{el}</Only>;
  const engineer = (el) => <Only roles={["IT_ENGINEER"]}>{el}</Only>;
  return (
    <BrowserRouter basename="/ticketing">
      <Routes>
        <Route path="/" element={<Navigate to={home} replace />} />
        <Route path="/admin/dashboard" element={admin(<AdminDashboard />)} />
        <Route path="/admin/users" element={admin(<Users />)} />
        <Route path="/admin/engineers" element={admin(<Engineers />)} />
        <Route path="/admin/tickets" element={admin(<Tickets />)} />
        <Route path="/admin/reports" element={admin(<Reports />)} />
        <Route path="/admin/AdminProfile" element={admin(<AdminProfile />)} />

        <Route path="/engineer/dashboard" element={engineer(<EngineerDashboard />)} />
        <Route path="/engineer/tickets" element={engineer(<AssignedTickets />)} />
        <Route path="/engineer/EngineerProfile" element={engineer(<EngineerProfile />)} />

        <Route path="/user/dashboard" element={<UserDashboard />} />
        <Route path="/user/create-ticket" element={<CreateTicket />} />
        <Route path="/user/profile" element={<UserProfile />} />
        <Route path="/user/tickets" element={<MyTickets />} />

        <Route path="*" element={<Navigate to={home} replace />} />
      </Routes>
    </BrowserRouter>
  );
}

export default App;
