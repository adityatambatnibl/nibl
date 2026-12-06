export function Alerts({ ok, err, warn }) {
    return (<>
        {err && <div className="alert err">{err}</div>}
        {warn && <div className="alert warn">{warn}</div>}
        {ok && <div className="alert ok">{ok}</div>}
    </>);
}

