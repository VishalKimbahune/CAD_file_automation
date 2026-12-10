import { ArrowLeft } from "lucide-react";
import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { RightInspector } from "./components/layout/RightInspector";
import { Sidebar } from "./components/layout/Sidebar";
import { TopNav } from "./components/layout/TopNav";
import { TopToolbar } from "./components/layout/TopToolbar";
import { UploadWorkspace } from "./components/workspace/UploadWorkspace";
import { WorkbenchProvider, useWorkbench } from "./context/WorkbenchContext";
import { DenseReconstructionPage } from "./pages/DenseReconstructionPage";
import {
  FeaturesPage,
  MeshesPage,
  PlannedStagePage,
  PointCloudsPage,
} from "./pages/GeometryStagePages";
import { HomeUploadPage } from "./pages/HomeUploadPage";
import { MyProjectsPage } from "./pages/MyProjectsPage";
import { ProcessingPage } from "./pages/ProcessingPage";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ReconstructionPage } from "./pages/ReconstructionPage";
import { ResultsPage } from "./pages/ResultsPage";
import { WorkbenchPage } from "./pages/WorkbenchPage";

function BackendOfflineBanner() {
  const { backendConnected, backendError, refreshSystemStatus } = useWorkbench();
  if (backendConnected || !backendError) return null;
  return (
    <div className="flex items-center justify-between border-b border-red-900 bg-red-950/40 px-4 py-1.5 text-xs text-red-200">
      <span>{backendError}</span>
      <button
        type="button"
        onClick={() => void refreshSystemStatus()}
        className="border border-red-700 bg-red-900/40 px-2 py-0.5 text-[11px] hover:bg-red-900/60"
      >
        Retry
      </button>
    </div>
  );
}

function SimplifiedShell() {
  return (
    <div className="flex min-h-screen flex-col bg-cad-bg text-cad-text">
      <TopNav />
      <BackendOfflineBanner />
      <main className="flex-1 px-4 pb-12 sm:px-6">
        <Routes>
          <Route path="/" element={<HomeUploadPage />} />
          <Route path="/create" element={<HomeUploadPage />} />
          <Route path="/projects" element={<MyProjectsPage />} />
          <Route path="/projects/:projectId/process" element={<ProcessingPage />} />
          <Route path="/projects/:projectId/results" element={<ResultsPage />} />
          <Route path="/process" element={<ProcessingPage />} />
          <Route path="/results" element={<ResultsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

function AdvancedShell() {
  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-cad-bg text-cad-text">
      <div className="flex items-center justify-between border-b border-cad-border bg-cad-surface px-3 py-1 text-[11px] text-cad-muted">
        <span>Advanced Technical Workspace (All reconstruction &amp; geometry controls)</span>
        <Link to="/" className="flex items-center gap-1 text-cad-accent hover:underline">
          <ArrowLeft className="h-3 w-3" />
          <span>Back to Simplified UI</span>
        </Link>
      </div>
      <TopToolbar />
      <BackendOfflineBanner />
      <div className="flex min-h-0 flex-1">
        <Sidebar />
        <main className="min-w-0 flex-1 overflow-y-auto p-4">
          <Routes>
            <Route path="/" element={<WorkbenchPage />} />
            <Route path="/upload" element={<UploadWorkspace mediaFilter="all" />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/images" element={<UploadWorkspace mediaFilter="image" />} />
            <Route path="/videos" element={<UploadWorkspace mediaFilter="video" />} />
            <Route path="/reconstruction" element={<ReconstructionPage />} />
            <Route path="/dense" element={<DenseReconstructionPage />} />
            <Route path="/point-clouds" element={<PointCloudsPage />} />
            <Route path="/meshes" element={<MeshesPage />} />
            <Route path="/features" element={<FeaturesPage />} />
            <Route
              path="/cad-models"
              element={
                <PlannedStagePage
                  title="CAD Models"
                  description="Editable parametric B-Rep and hybrid NURBS CAD generation."
                  stepLabel="Planned for Step 11+"
                />
              }
            />
            <Route
              path="/exports"
              element={
                <PlannedStagePage
                  title="Exports"
                  description="STEP (AP214/AP242), IGES, and validated mesh fallback exports."
                  stepLabel="Planned for Step 11+"
                />
              }
            />
            <Route path="*" element={<Navigate to="/advanced" replace />} />
          </Routes>
        </main>
        <RightInspector />
      </div>
    </div>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <WorkbenchProvider>
        <Routes>
          <Route path="/advanced/*" element={<AdvancedShell />} />
          <Route path="/*" element={<SimplifiedShell />} />
        </Routes>
      </WorkbenchProvider>
    </BrowserRouter>
  );
}

export default App;
