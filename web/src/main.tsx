import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./styles/tokens.css";
import "./styles/base.css";

const root = document.getElementById("root");
if (!root) throw new Error("index.html has no #root element");

// The release report is the first screen (SPEC 5.6). Until it exists there is nothing to show.
createRoot(root).render(<StrictMode>{null}</StrictMode>);
