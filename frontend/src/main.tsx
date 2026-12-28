import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/liquid-glass.css";
import "./styles/planner.css";
import "./styles/paperdoll.css";
import "./styles/studio.css";
import "./styles/build-diff.css";
import "./styles/overlay.css";
import App from "./App";
import OverlayApp from "./components/OverlayApp";

const isOverlayMode =
  window.location.search.includes("overlay=1") ||
  window.location.hash === "#overlay";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    {isOverlayMode ? <OverlayApp /> : <App />}
  </StrictMode>
);
