import "@fontsource/inter/400.css";
import "@fontsource/inter/500.css";
import "@fontsource/inter/600.css";
import "@fontsource/inter/700.css";
import "@fontsource/ibm-plex-mono/400.css";
import "@fontsource/ibm-plex-mono/500.css";
import "./styles/app.css";
import "./styles/analysis.css";
import "./styles/relations.css";
import "./styles/guardrails.css";
import "./styles/help.css";
import "./i18n";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { ApiError, reportClientError } from "./api/client";
import { App } from "./App";

function report(err: unknown) {
  // Server-side failures are logged by the API; report only what the server cannot see.
  if (err instanceof ApiError && (err.status === 0 || err.status >= 500)) reportClientError("request", `${err.code}: ${err.message}`, err.requestId);
}

const queryClient = new QueryClient({
  queryCache: new QueryCache({ onError: report }),
  mutationCache: new MutationCache({ onError: report }),
  defaultOptions: {
    // Reads retry with backoff; writes never retry on their own (docs/RELIABILITY.md, User interface).
    queries: {
      retry: (n, err) => n < 3 && !(err instanceof ApiError && err.status >= 400 && err.status < 500),
      refetchOnWindowFocus: true,
    },
    mutations: { retry: false },
  },
});

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </QueryClientProvider>
  </StrictMode>,
);
