import * as RT from "@radix-ui/react-tooltip";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import "./index.css";
import CaseLayout from "./pages/CaseLayout";
import Cases from "./pages/Cases";
import LibraryPage from "./pages/Library";
import NewCase from "./pages/NewCase";
import Queue from "./pages/Queue";
import { UserProvider } from "./user";

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 } } });

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <QueryClientProvider client={qc}>
      <RT.Provider>
        <BrowserRouter>
          <UserProvider>
            <Layout>
              <Routes>
                <Route path="/" element={<Cases />} />
                <Route path="/new" element={<NewCase />} />
                <Route path="/queue" element={<Queue />} />
                <Route path="/library" element={<LibraryPage />} />
                <Route path="/deals/:id/*" element={<CaseLayout />} />
              </Routes>
            </Layout>
          </UserProvider>
        </BrowserRouter>
      </RT.Provider>
    </QueryClientProvider>
  </React.StrictMode>,
);
