import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";

import { AuthProvider } from "./auth/AuthContext";
import { ToastProvider } from "./components/Toast";
import { FeedbackButton } from "./components/Feedback";
import { App } from "./App";
import { applyPersonalization } from "./lib/theme";
import "./index.css";

// Re-apply saved personal hues (accent + background) before the React tree paints.
applyPersonalization();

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

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <ToastProvider>
          <BrowserRouter>
            <App />
          </BrowserRouter>
          <FeedbackButton />
        </ToastProvider>
      </AuthProvider>
    </QueryClientProvider>
  </StrictMode>,
);
