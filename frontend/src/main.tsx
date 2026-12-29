import "@fontsource-variable/inter/wght.css";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, RouterProvider } from "react-router-dom";
import { Button, FeedbackProvider, Notice } from "./components/ui";
import { Layout } from "./components/Layout";
import { AppProvider } from "./lib/app";
import { Dashboard } from "./pages/Dashboard";
import { History } from "./pages/History";
import { NotFound } from "./pages/NotFound";
import { SettingsPage } from "./pages/Settings";
import { Transcript } from "./pages/Transcript";
import { Upload } from "./pages/Upload";
import "./styles.css";

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: "/", element: <Dashboard /> },
      { path: "/yeni", element: <Upload /> },
      { path: "/tarixce", element: <History /> },
      { path: "/yazi/:id", element: <Transcript /> },
      { path: "/parametrler", element: <SettingsPage /> },
      { path: "*", element: <NotFound /> },
    ],
  },
]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <FeedbackProvider>
      <AppProvider
        fallback={(error, retry) => (
          <div className="boot">
            {error ? (
              <>
                <Notice kind="error">{error.message}</Notice>
                <Button variant="primary" onClick={retry}>
                  Yenidən cəhd et
                </Button>
              </>
            ) : (
              <p>Yüklənir…</p>
            )}
          </div>
        )}
      >
        <RouterProvider router={router} />
      </AppProvider>
    </FeedbackProvider>
  </StrictMode>,
);
