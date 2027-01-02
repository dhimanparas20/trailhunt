import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AuthProvider } from "./auth/AuthContext";
import { ToastProvider } from "./components/Toast";
import { FeedbackButton } from "./components/Feedback";
import { App } from "./App";
import { applyEffectiveTheme } from "./lib/theme";
import { listenForInstall } from "./lib/install";
import { ensureServiceWorker } from "./lib/notifications";
import "./index.css";

// Resolve the theme before first paint: light for visitors, OS preference
// once signed in (an explicit toggle always wins).
applyEffectiveTheme(Boolean(localStorage.getItem("trailhunt_access") || localStorage.getItem("trailhunt_refresh")));

listenForInstall();

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      retry: 1,
      // Short staleness window: switching pages (browse → requests → trips…)
      // always shows current data without a manual refresh. Mutations still
      // invalidate the queries they touch, so flows update instantly.
      staleTime: 5_000,
      refetchOnWindowFocus: false,
    },
  },
});

// Caches the app shell so it opens without signal. Not on the dev server.
if (import.meta.env.PROD) window.addEventListener("load", () => void ensureServiceWorker());

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <BrowserRouter>
            <App />
            <FeedbackButton />
          </BrowserRouter>
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
