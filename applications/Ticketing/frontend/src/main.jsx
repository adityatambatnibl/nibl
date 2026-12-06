import React from "react";
import ReactDOM from "react-dom/client";
import App from "./App.jsx";
import "./index.css";
import { startSession } from "./session";
import Blocked from "./components/Blocked";

const root = ReactDOM.createRoot(document.getElementById("root"));

startSession().then((s) => {
  if (s.redirecting) return;
  root.render(
    <React.StrictMode>
      {s.ok ? <App /> : <Blocked message={s.message} />}
    </React.StrictMode>
  );
});
