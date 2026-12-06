// IT Engineers = approved people whose IT Support role is "IT Engineer".
// To add one: the person registers in the NIBL portal, then Users & Approvals -> role "IT Engineer".
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import AdminLayout from "../../layouts/AdminLayout";
import { getUsers } from "../../services/adminService";
import { wsService } from "../../services/websocketService";

function Engineers() {
  const [users, setUsers] = useState([]);
  const [loaded, setLoaded] = useState(false);

  const loadUsers = async () => {
    try {
      const response = await getUsers();
      setUsers((response.data || []).filter((u) => u.role === "IT_ENGINEER"));
    } catch (error) {
      console.error("Failed to load engineers:", error);
    } finally {
      setLoaded(true);
    }
  };

  useEffect(() => {
    loadUsers();
    wsService.connect(() => {
      wsService.subscribe("/topic/users", () => loadUsers());
    });
    return () => wsService.unsubscribe("/topic/users");
  }, []);

  return (
    <AdminLayout>
      <div>
        <div className="flex justify-between items-center mb-6">
          <div>
            <h1 className="text-xl font-bold">IT Engineers</h1>
            <p className="text-sm text-gray-500">New tickets are shared in turn between approved, active engineers.</p>
          </div>
          <Link to="/admin/users" className="bg-red-600 text-white px-4 py-2 rounded hover:bg-red-900 transition text-sm">
            Add / change in Users &amp; Approvals
          </Link>
        </div>

        <div className="bg-white rounded-lg shadow overflow-hidden">
          <table className="w-full">
            <thead className="bg-gray-100">
              <tr>
                <th className="p-4 text-left">SR No</th>
                <th className="p-4 text-left">Name</th>
                <th className="p-4 text-left">Email</th>
                <th className="p-4 text-left">Mobile</th>
                <th className="p-4 text-left">Department</th>
                <th className="p-4 text-left">Status</th>
              </tr>
            </thead>
            <tbody>
              {users.length === 0 ? (
                <tr>
                  <td colSpan="6" className="p-6 text-center text-gray-500">
                    {loaded ? <>No engineers yet. Give someone the role &quot;IT Engineer&quot; in Users &amp; Approvals.</> : "Loading engineers..."}
                  </td>
                </tr>
              ) : (
                users.map((user, index) => (
                  <tr key={user.id} className="border-t hover:bg-gray-50 transition-colors">
                    <td className="p-4">{index + 1}</td>
                    <td className="p-4 font-medium text-gray-900">{user.firstName} {user.lastName}</td>
                    <td className="p-4 text-gray-600">{user.email}</td>
                    <td className="p-4 text-gray-600">{user.mobileNo || "—"}</td>
                    <td className="p-4 text-gray-600">{user.department || "—"}</td>
                    <td className="p-4 text-gray-600">
                      {user.active === false ? "Inactive" : (user.status || "APPROVED").toLowerCase()}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </AdminLayout>
  );
}

export default Engineers;
