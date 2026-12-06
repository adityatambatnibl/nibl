// Clean line icons (same stroke style everywhere) - replaces the emoji symbols.
const P = {
    plus: "M12 5v14M5 12h14",
    edit: "M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4",
    trash: "M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3",
    download: "M12 4v11M7 10l5 5 5-5M5 20h14",
    file: "M14 3H6v18h12V7l-4-4zM14 3v4h4",
    alert: "M12 3 2 20h20L12 3zM12 10v4M12 17h.01",
    check: "M20 6 9 17l-5-5",
};
export default function Icon({ name, size = 15 }) {
    return (
        <svg className="ico" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
            strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d={P[name]} />
        </svg>
    );
}
