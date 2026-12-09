import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { RightInspector } from "./components/layout/RightInspector";
import { Sidebar } from "./components/layout/Sidebar";
import { TopToolbar } from "./components/layout/TopToolbar";
import { UploadWorkspace } from "./components/workspace/UploadWorkspace";
import { WorkbenchProvider, useWorkbench } from "./context/WorkbenchContext";
import {
  FeaturesPage,
  MeshesPage,
  PlannedStagePage,
  PointCloudsPage,
} from "./pages/GeometryStagePages";
import { ProjectsPage } from "./pages/ProjectsPage";
import { ReconstructionPage } from "./pages/ReconstructionPage";

function WorkbenchShell() {
  const { backendConnected, backendError, refreshSystemStatus } = useWorkbench();

  return (
    <div className="flex h-screen w-screen flex-col overflow-hidden bg-cad-bg text-cad-text">
      <TopToolbar />

      {!backendConnected && backendError && (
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
      )}

      <div className="flex min-h-0 flex-1">
        <Sidebar />

        <main className="min-w-0 flex-1 overflow-y-auto p-4">
          <Routes>
            <Route path="/" element={<UploadWorkspace mediaFilter="all" />} />
            <Route path="/projects" element={<ProjectsPage />} />
            <Route path="/images" element={<UploadWorkspace mediaFilter="image" />} />
            <Route path="/videos" element={<UploadWorkspace mediaFilter="video" />} />
            <Route path="/reconstruction" element={<ReconstructionPage />} />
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
            <Route path="*" element={<Navigate to="/" replace />} />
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
        <WorkbenchShell />
      </WorkbenchProvider>
    </BrowserRouter>
  );
}

export default App;
