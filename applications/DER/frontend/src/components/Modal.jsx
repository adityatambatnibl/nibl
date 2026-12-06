import { useEffect } from "react";
import { createPortal } from "react-dom";

export default function Modal({ title, sub, children, footer, onClose, narrow = false }) {
    useEffect(() => {
        const k = (e) => e.key === "Escape" && onClose?.();
        window.addEventListener("keydown", k);
        return () => window.removeEventListener("keydown", k);
    }, [onClose]);
    return createPortal(
        <div className="mback" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
            <div className={`modal${narrow ? " narrow" : ""}`} role="dialog" aria-modal="true">
                <h3>{title}</h3>
                {sub && <div className="sub">{sub}</div>}
                {children}
                {footer && <div className="foot">{footer}</div>}
            </div>
        </div>, document.body);
}
