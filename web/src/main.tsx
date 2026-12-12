import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import { CurrencyProvider } from "./currency";
import { LiveProvider } from "./live";
import "./styles.css";

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <CurrencyProvider>
      <LiveProvider>
        <App />
      </LiveProvider>
    </CurrencyProvider>
  </StrictMode>,
);
