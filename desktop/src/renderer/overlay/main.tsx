import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { Overlay } from "./Overlay.js";

const root = document.getElementById("root");
if (!root) throw new Error("Overlay root element not found");

createRoot(root).render(
  <StrictMode>
    <Overlay />
  </StrictMode>,
);
