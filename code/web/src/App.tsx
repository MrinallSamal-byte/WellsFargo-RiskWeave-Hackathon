import React, { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { Layout } from "./components/Layout";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { ToastProvider } from "./components/toast";
import { LoadingState } from "./components/ui";
import { DashboardPage } from "./pages/DashboardPage";

const RiskRadarPage = lazy(() => import("./pages/RiskRadarPage").then((m) => ({ default: m.RiskRadarPage })));
const InsightDetailPage = lazy(() => import("./pages/InsightDetailPage").then((m) => ({ default: m.InsightDetailPage })));
const GraphExplorerPage = lazy(() => import("./pages/GraphExplorerPage").then((m) => ({ default: m.GraphExplorerPage })));
const SignalsPage = lazy(() => import("./pages/SignalsPage").then((m) => ({ default: m.SignalsPage })));
const AuditPage = lazy(() => import("./pages/AuditPage").then((m) => ({ default: m.AuditPage })));
const EvaluationPage = lazy(() => import("./pages/EvaluationPage").then((m) => ({ default: m.EvaluationPage })));
const ControlsPage = lazy(() => import("./pages/ControlsHealthPage").then((m) => ({ default: m.ControlsPage })));
const DataHealthPage = lazy(() => import("./pages/ControlsHealthPage").then((m) => ({ default: m.DataHealthPage })));
const OversightPage = lazy(() => import("./pages/OversightPage").then((m) => ({ default: m.OversightPage })));
const PlaybooksPage = lazy(() => import("./pages/OversightPage").then((m) => ({ default: m.PlaybooksPage })));
const EntityProfilePage = lazy(() => import("./pages/EntityProfilePage").then((m) => ({ default: m.EntityProfilePage })));
const AboutPage = lazy(() => import("./pages/AboutPage").then((m) => ({ default: m.AboutPage })));

function ScreenGuard({ children }: { children: React.ReactNode }) {
  const { pathname } = useLocation();
  return <ErrorBoundary resetKey={pathname}>{children}</ErrorBoundary>;
}

export function App() {
  return (
    <BrowserRouter>
      <ToastProvider>
        <Layout>
          <ScreenGuard>
          <Suspense fallback={<div className="card card-pad"><LoadingState label="Loading view…" /></div>}>
            <Routes>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/radar" element={<RiskRadarPage />} />
              <Route path="/insights/:id" element={<InsightDetailPage />} />
              <Route path="/graph" element={<GraphExplorerPage />} />
              <Route path="/entities" element={<EntityProfilePage />} />
              <Route path="/entities/:id" element={<EntityProfilePage />} />
              <Route path="/signals" element={<SignalsPage />} />
              <Route path="/controls" element={<ControlsPage />} />
              <Route path="/data-health" element={<DataHealthPage />} />
              <Route path="/audit" element={<AuditPage />} />
              <Route path="/evaluation" element={<EvaluationPage />} />
              <Route path="/oversight" element={<OversightPage />} />
              <Route path="/playbooks" element={<PlaybooksPage />} />
              <Route path="/about" element={<AboutPage />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
          </ScreenGuard>
        </Layout>
      </ToastProvider>
    </BrowserRouter>
  );
}

export default App;
