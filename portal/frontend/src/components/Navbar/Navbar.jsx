// Header of the signed-in portal pages (same look as the old OIPM workspace header).
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../../context/AuthContext";
import { getHubMe, hasAdmin } from "../../services/adminHubService";
import BrandLogos from "../Brand/BrandLogos";

export default function Navbar() {
    const { user, logout, token } = useAuth();
    const navigate = useNavigate();
    // Admin button: only for people who administer at least one project (Admin hub).
    const [isAdmin, setIsAdmin] = useState(false);
    useEffect(() => {
        let alive = true;
        if (token) getHubMe(token).then((me) => alive && setIsAdmin(hasAdmin(me)));
        return () => { alive = false; };
    }, [token]);

    async function handleLogout() {
        await logout();
        navigate("/login", { replace: true });
    }

    return (
        <header className="module-header">
            <div className="module-brand" style={{ cursor: "pointer" }} onClick={() => navigate("/")}>
                <BrandLogos size="sm" />
            </div>
            <div className="module-header-right">
                <div className="module-user">
                    <span>Welcome</span>
                    <strong>{user?.full_name}</strong>
                </div>
                {isAdmin && (
                    <button className="logout-button portal-nav-button" type="button" onClick={() => navigate("/admin-hub")}>Admin</button>
                )}
                <button className="logout-button portal-nav-button" type="button" onClick={() => navigate("/profile")}>Profile</button>
                <button className="logout-button" onClick={handleLogout} type="button">Logout</button>
            </div>
        </header>
    );
}
