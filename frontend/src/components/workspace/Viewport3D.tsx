import { Canvas, useFrame, useThree } from "@react-three/fiber";
import axios from "axios";
import { AlertCircle, Eye, EyeOff, Grid, Layers, Maximize2, Move3d } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { PLYLoader } from "three/examples/jsm/loaders/PLYLoader.js";
import { STLLoader } from "three/examples/jsm/loaders/STLLoader.js";
import { extractApiError } from "../../api/client";
import type {
  DisplayMode,
  LoadedGeometryStats,
  ViewerArtifactDescriptor,
} from "../../api/types";
import { useWorkbench } from "../../context/WorkbenchContext";

function disposeObjectTree(root: THREE.Object3D): void {
  root.traverse((obj) => {
    if ("geometry" in obj && obj.geometry instanceof THREE.BufferGeometry) {
      obj.geometry.dispose();
    }
    if ("material" in obj && obj.material) {
      const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
      for (const mat of mats) {
        if (mat && typeof mat === "object") {
          for (const value of Object.values(mat)) {
            if (value instanceof THREE.Texture) {
              value.dispose();
            }
          }
          if ("dispose" in mat && typeof mat.dispose === "function") {
            mat.dispose();
          }
        }
      }
    }
  });
}

function applyDisplayModeToGroup(
  root: THREE.Object3D,
  mode: DisplayMode,
  pointSize: number,
  bboxDiag: number
): void {
  const scaledPointSize = Math.max(bboxDiag * 0.004 * (pointSize / 3), 0.015);
  root.traverse((obj) => {
    if (obj instanceof THREE.Points) {
      obj.visible = true;
      if (obj.material instanceof THREE.PointsMaterial) {
        obj.material.size = scaledPointSize;
        obj.material.needsUpdate = true;
      }
      return;
    }

    if (obj instanceof THREE.Mesh) {
      const overlayPoints = obj.userData?.overlayPoints as THREE.Points | undefined;
      if (mode === "points") {
        obj.visible = false;
        if (overlayPoints) {
          overlayPoints.visible = true;
          if (overlayPoints.material instanceof THREE.PointsMaterial) {
            overlayPoints.material.size = scaledPointSize;
            overlayPoints.material.needsUpdate = true;
          }
        }
      } else {
        obj.visible = true;
        if (overlayPoints) overlayPoints.visible = false;
        const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
        for (const m of mats) {
          if (m instanceof THREE.MeshStandardMaterial) {
            m.wireframe = mode === "wireframe";
            m.needsUpdate = true;
          }
        }
      }
    }
  });
}

function measureLoadedGroup(root: THREE.Object3D, format: string): LoadedGeometryStats {
  let vertexCount = 0;
  let faceCount = 0;
  let hasVertexColors = false;
  let hasAnyMesh = false;

  root.traverse((obj) => {
    if (obj instanceof THREE.Points && !obj.userData?.isOverlay) {
      const pos = obj.geometry.getAttribute("position");
      if (pos) vertexCount += pos.count;
      if (obj.geometry.hasAttribute("color")) hasVertexColors = true;
    } else if (obj instanceof THREE.Mesh) {
      hasAnyMesh = true;
      const geom = obj.geometry as THREE.BufferGeometry;
      const pos = geom.getAttribute("position");
      if (pos) vertexCount += pos.count;
      if (geom.index) {
        faceCount += Math.floor(geom.index.count / 3);
      } else if (pos) {
        faceCount += Math.floor(pos.count / 3);
      }
      if (geom.hasAttribute("color")) hasVertexColors = true;
    }
  });

  const box = new THREE.Box3().setFromObject(root);
  const min = box.isEmpty() ? new THREE.Vector3(0, 0, 0) : box.min;
  const max = box.isEmpty() ? new THREE.Vector3(0, 0, 0) : box.max;
  const extent = new THREE.Vector3().subVectors(max, min);
  const center = new THREE.Vector3().addVectors(min, max).multiplyScalar(0.5);

  return {
    vertexCount,
    faceCount,
    hasVertexColors,
    isPointCloud: !hasAnyMesh || faceCount === 0,
    boundingBox: {
      min_bound: [min.x, min.y, min.z],
      max_bound: [max.x, max.y, max.z],
      extent: [extent.x, extent.y, extent.z],
      center: [center.x, center.y, center.z],
    },
    format,
  };
}

function buildSceneGroupFromGeometry(
  geometry: THREE.BufferGeometry,
  pointSize: number
): THREE.Group {
  const group = new THREE.Group();
  const hasFaces = Boolean(geometry.index && geometry.index.count >= 3);
  const hasColors = geometry.hasAttribute("color");

  geometry.computeBoundingBox();
  const box = geometry.boundingBox ?? new THREE.Box3();
  const diag = box.isEmpty()
    ? 1.0
    : Math.max(box.getSize(new THREE.Vector3()).length(), 1e-4);

  if (!hasFaces) {
    const mat = new THREE.PointsMaterial({
      size: Math.max(diag * 0.008 * (pointSize / 3), 0.02),
      sizeAttenuation: true,
      vertexColors: hasColors,
      color: hasColors ? 0xffffff : 0x38bdf8,
    });
    const points = new THREE.Points(geometry, mat);
    group.add(points);
    return group;
  }

  if (!geometry.hasAttribute("normal")) {
    geometry.computeVertexNormals();
  }

  const meshMat = new THREE.MeshStandardMaterial({
    color: hasColors ? 0xffffff : 0xcbd5e1,
    vertexColors: hasColors,
    roughness: 0.48,
    metalness: 0.15,
    side: THREE.DoubleSide,
  });
  const mesh = new THREE.Mesh(geometry, meshMat);

  // Create point-cloud overlay geometry sharing vertex buffer so switching to Points mode is instant
  const overlayMat = new THREE.PointsMaterial({
    size: Math.max(diag * 0.005 * (pointSize / 3), 0.015),
    sizeAttenuation: true,
    vertexColors: hasColors,
    color: hasColors ? 0xffffff : 0x38bdf8,
  });
  const overlayPoints = new THREE.Points(geometry, overlayMat);
  overlayPoints.visible = false;
  overlayPoints.userData.isOverlay = true;
  mesh.userData.overlayPoints = overlayPoints;

  group.add(mesh);
  group.add(overlayPoints);
  return group;
}

interface SceneContentProps {
  loadedGroup: THREE.Group | null;
  displayMode: DisplayMode;
  showGrid: boolean;
  showAxes: boolean;
  showPrimaryLayer: boolean;
  pointSize: number;
  fitTrigger: number;
}

function SceneContent({
  loadedGroup,
  displayMode,
  showGrid,
  showAxes,
  showPrimaryLayer,
  pointSize,
  fitTrigger,
}: SceneContentProps) {
  const { camera, gl } = useThree();
  const controlsRef = useRef<OrbitControls | null>(null);
  const holderRef = useRef<THREE.Group | null>(null);
  const [gridMeta, setGridMeta] = useState<{ size: number; center: [number, number, number] }>({
    size: 10,
    center: [0, 0, 0],
  });

  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controlsRef.current = controls;
    return () => {
      controls.dispose();
    };
  }, [camera, gl]);

  useFrame(() => {
    controlsRef.current?.update();
  });

  // Fit camera and update grid when a new group is loaded or fit button triggered
  useEffect(() => {
    if (!loadedGroup) {
      setGridMeta({ size: 10, center: [0, 0, 0] });
      return;
    }

    const box = new THREE.Box3().setFromObject(loadedGroup);
    if (box.isEmpty()) return;

    const size = box.getSize(new THREE.Vector3());
    const center = box.getCenter(new THREE.Vector3());
    const maxDim = Math.max(size.x, size.y, size.z, 0.25);

    const persp = camera as THREE.PerspectiveCamera;
    const fovRad = THREE.MathUtils.degToRad(persp.fov || 45);
    const dist = (maxDim * 1.35) / Math.tan(fovRad * 0.5);

    camera.position.set(center.x + dist * 0.72, center.y + dist * 0.55, center.z + dist * 0.72);
    camera.near = Math.max(dist * 0.001, 1e-4);
    camera.far = Math.max(dist * 50, 100);
    camera.updateProjectionMatrix();

    if (controlsRef.current) {
      controlsRef.current.target.copy(center);
      controlsRef.current.update();
    }

    const gridSpan = Math.max(maxDim * 2.5, 2);
    setGridMeta({ size: gridSpan, center: [center.x, box.min.y, center.z] });
  }, [loadedGroup, fitTrigger, camera]);

  // Apply display mode and point size updates reactively without re-downloading
  useEffect(() => {
    if (!loadedGroup) return;
    const box = new THREE.Box3().setFromObject(loadedGroup);
    const diag = box.isEmpty() ? 1.0 : Math.max(box.getSize(new THREE.Vector3()).length(), 1e-4);
    applyDisplayModeToGroup(loadedGroup, displayMode, pointSize, diag);
  }, [loadedGroup, displayMode, pointSize]);

  return (
    <>
      <color attach="background" args={["#0f1217"]} />
      <ambientLight intensity={0.7} />
      <directionalLight position={[10, 14, 10]} intensity={0.9} />
      <directionalLight position={[-10, -8, -10]} intensity={0.35} />
      {showGrid && (
        <gridHelper
          args={[gridMeta.size, 20, "#3b4252", "#22262e"]}
          position={gridMeta.center}
        />
      )}
      {showAxes && (
        <axesHelper
          args={[Math.max(gridMeta.size * 0.25, 0.5)]}
          position={loadedGroup ? gridMeta.center : [0, 0, 0]}
        />
      )}
      <group ref={holderRef} visible={showPrimaryLayer}>
        {loadedGroup && <primitive object={loadedGroup} />}
      </group>
    </>
  );
}

export function Viewport3D({
  artifactOverride,
  heightClass = "h-[540px]",
  simplified = false,
}: {
  artifactOverride?: ViewerArtifactDescriptor | null;
  heightClass?: string;
  simplified?: boolean;
}) {
  const {
    availableArtifacts,
    selectedArtifact: contextArtifact,
    setSelectedArtifactId,
    displayMode,
    setDisplayMode,
    showGrid,
    setShowGrid,
    showAxes,
    setShowAxes,
    showPrimaryLayer,
    setShowPrimaryLayer,
    pointSize,
    setPointSize,
    fitTrigger,
    triggerFitToObject,
    loadedGeometryStats,
    setLoadedGeometryStats,
  } = useWorkbench();

  const artifact = artifactOverride !== undefined ? artifactOverride : contextArtifact;

  const [loadedGroup, setLoadedGroup] = useState<THREE.Group | null>(null);
  const activeGroupRef = useRef<THREE.Group | null>(null);
  const [loading, setLoading] = useState(false);
  const [progressPct, setProgressPct] = useState<number | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let cancelled = false;

    const cleanupCurrent = () => {
      if (activeGroupRef.current) {
        disposeObjectTree(activeGroupRef.current);
        activeGroupRef.current = null;
      }
      setLoadedGroup(null);
    };

    if (!artifact) {
      cleanupCurrent();
      setLoadedGeometryStats(null);
      setLoadError(null);
      setLoading(false);
      setProgressPct(null);
      return;
    }

    setLoading(true);
    setProgressPct(0);
    setLoadError(null);

    void (async () => {
      try {
        const resp = await axios.get<ArrayBuffer>(artifact.downloadUrl, {
          responseType: "arraybuffer",
          signal: controller.signal,
          onDownloadProgress: (evt) => {
            if (evt.total && evt.total > 0) {
              setProgressPct(Math.min(100, Math.round((evt.loaded * 100) / evt.total)));
            }
          },
        });

        if (cancelled) return;
        // Yield briefly so progress bar and spinner update cleanly before parsing large binaries
        await new Promise((resolve) => window.setTimeout(resolve, 0));
        if (cancelled) return;

        let newGroup: THREE.Group;
        if (artifact.format === "ply") {
          const loader = new PLYLoader();
          const geometry = loader.parse(resp.data);
          newGroup = buildSceneGroupFromGeometry(geometry, pointSize);
        } else if (artifact.format === "stl") {
          const loader = new STLLoader();
          const geometry = loader.parse(resp.data);
          newGroup = buildSceneGroupFromGeometry(geometry, pointSize);
        } else if (artifact.format === "glb") {
          const loader = new GLTFLoader();
          const gltf = await new Promise<{ scene: THREE.Group }>((resolve, reject) => {
            loader.parse(
              resp.data,
              "",
              (parsed) => resolve(parsed),
              (err) => reject(err)
            );
          });
          newGroup = gltf.scene;
          // Ensure double-sided PBR visibility and point-mode overlay support on GLB meshes
          newGroup.traverse((obj) => {
            if (obj instanceof THREE.Mesh) {
              const mats = Array.isArray(obj.material) ? obj.material : [obj.material];
              for (const m of mats) {
                if (m instanceof THREE.MeshStandardMaterial) {
                  m.side = THREE.DoubleSide;
                }
              }
            }
          });
        } else {
          throw new Error(`Unsupported 3D format '${artifact.format}'.`);
        }

        if (cancelled) {
          disposeObjectTree(newGroup);
          return;
        }

        cleanupCurrent();
        activeGroupRef.current = newGroup;
        setLoadedGroup(newGroup);
        setLoadedGeometryStats(measureLoadedGroup(newGroup, artifact.format));
      } catch (err) {
        if (cancelled || axios.isCancel(err)) return;
        cleanupCurrent();
        setLoadedGeometryStats(null);
        setLoadError(extractApiError(err).message);
      } finally {
        if (!cancelled) {
          setLoading(false);
          setProgressPct(null);
        }
      }
    })();

    return () => {
      cancelled = true;
      controller.abort();
      if (activeGroupRef.current) {
        disposeObjectTree(activeGroupRef.current);
        activeGroupRef.current = null;
      }
    };
    // Intentionally exclude pointSize so changing slider does not re-download geometry
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [artifact?.downloadUrl, artifact?.id]);

  return (
    <div className={`relative flex ${heightClass} w-full flex-col border border-cad-border bg-[#0f1217]`}>
      {/* Viewport Header Strip */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cad-border bg-cad-panel px-3 py-1.5 text-xs">
        <div className="flex items-center gap-2">
          <Move3d className="h-3.5 w-3.5 text-cad-accent" />
          <span className="font-semibold text-cad-text uppercase">
            {simplified ? "3D Preview" : artifact ? artifact.stageLabel : "3D Engineering Viewport"}
          </span>
          {simplified && availableArtifacts.length > 0 && (
            <select
              value={artifact?.id ?? ""}
              onChange={(e) => setSelectedArtifactId(e.target.value || null)}
              aria-label="Select 3D view"
              className="max-w-[220px] border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] text-cad-text focus:border-cad-accent focus:outline-none"
            >
              {availableArtifacts.map((art) => (
                <option key={art.id} value={art.id}>
                  {art.stageLabel} ({art.format.toUpperCase()})
                </option>
              ))}
            </select>
          )}
          {!simplified && artifact && (
            <span className="border border-cad-border bg-cad-surface px-1.5 py-0.5 font-mono text-[10px] text-cad-muted uppercase">
              {artifact.format}
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {/* Display Modes */}
          <div className="flex border border-cad-border bg-cad-surface text-[11px]">
            {(["shaded", "wireframe", "points"] as DisplayMode[]).map((mode) => (
              <button
                key={mode}
                type="button"
                onClick={() => setDisplayMode(mode)}
                className={`px-2 py-0.5 capitalize ${
                  displayMode === mode
                    ? "bg-cad-accent text-white"
                    : "text-cad-muted hover:text-cad-text"
                }`}
              >
                {mode}
              </button>
            ))}
          </div>

          {!simplified && (
            <button
              type="button"
              onClick={() => setShowPrimaryLayer(!showPrimaryLayer)}
              title="Toggle geometry layer visibility"
              className={`flex items-center gap-1 border border-cad-border px-2 py-0.5 text-[11px] ${
                showPrimaryLayer ? "bg-cad-elevated text-cad-text" : "bg-cad-surface text-cad-muted"
              }`}
            >
              {showPrimaryLayer ? <Eye className="h-3 w-3" /> : <EyeOff className="h-3 w-3" />}
              <span>Layer</span>
            </button>
          )}

          <button
            type="button"
            onClick={() => setShowGrid(!showGrid)}
            title="Toggle ground grid"
            className={`flex items-center gap-1 border border-cad-border px-2 py-0.5 text-[11px] ${
              showGrid ? "bg-cad-elevated text-cad-text" : "bg-cad-surface text-cad-muted"
            }`}
          >
            <Grid className="h-3 w-3" />
            <span>Grid</span>
          </button>

          {!simplified && (
            <button
              type="button"
              onClick={() => setShowAxes(!showAxes)}
              title="Toggle XYZ axes"
              className={`flex items-center gap-1 border border-cad-border px-2 py-0.5 text-[11px] ${
                showAxes ? "bg-cad-elevated text-cad-text" : "bg-cad-surface text-cad-muted"
              }`}
            >
              <Layers className="h-3 w-3" />
              <span>Axes</span>
            </button>
          )}

          <button
            type="button"
            onClick={triggerFitToObject}
            disabled={!loadedGroup}
            title="Fit camera to object bounding box"
            className="flex items-center gap-1 border border-cad-border bg-cad-surface px-2 py-0.5 text-[11px] text-cad-text hover:bg-cad-elevated disabled:opacity-40"
          >
            <Maximize2 className="h-3 w-3" />
            <span>Fit</span>
          </button>

          {(displayMode === "points" || loadedGeometryStats?.isPointCloud) && (
            <label className="ml-1 flex items-center gap-1.5 text-[11px] text-cad-muted">
              <span>Pt:</span>
              <input
                type="range"
                min={1}
                max={10}
                step={0.5}
                value={pointSize}
                onChange={(e) => setPointSize(Number(e.target.value))}
                className="w-14 accent-cad-accent"
              />
            </label>
          )}
        </div>
      </div>

      {/* Three.js Canvas */}
      <div className="relative flex-1">
        <Canvas camera={{ position: [4, 3, 4], fov: 45 }}>
          <SceneContent
            loadedGroup={loadedGroup}
            displayMode={displayMode}
            showGrid={showGrid}
            showAxes={showAxes}
            showPrimaryLayer={showPrimaryLayer}
            pointSize={pointSize}
            fitTrigger={fitTrigger}
          />
        </Canvas>

        {/* Loading Progress Overlay */}
        {loading && (
          <div className="absolute inset-0 flex flex-col items-center justify-center bg-[#0f1217]/80 text-xs text-cad-text">
            <div className="mb-2 font-mono">
              Loading 3D geometry{progressPct !== null ? ` (${progressPct}%)` : "..."}
            </div>
            <div className="h-1.5 w-52 bg-cad-border">
              <div
                className="h-full bg-cad-accent transition-all"
                style={{ width: `${progressPct ?? 25}%` }}
              />
            </div>
          </div>
        )}

        {/* Explicit Error Overlay */}
        {loadError && !loading && (
          <div className="absolute top-3 left-3 right-3 flex items-start gap-2 border border-red-800/80 bg-red-950/90 p-3 text-xs text-red-200">
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-400" />
            <div>
              <div className="font-semibold">Failed to load 3D artifact</div>
              <div className="mt-0.5">{loadError}</div>
            </div>
          </div>
        )}

        {/* Honest Empty State (no fake cube/geometry!) */}
        {!artifact && !loading && !loadError && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="border border-cad-border bg-cad-panel/90 px-4 py-3 text-center text-xs text-cad-muted">
              <div className="font-semibold text-cad-text">No 3D Model Generated Yet</div>
              <p className="mt-1 max-w-md">
                {simplified
                  ? "Once 3D reconstruction or mesh generation completes, your actual 3D model will appear here."
                  : "Run COLMAP sparse reconstruction, Open3D point-cloud processing, or surface mesh reconstruction to render actual 3D geometry in this viewport."}
              </p>
            </div>
          </div>
        )}

        {/* Bottom Telemetry HUD */}
        <div className="pointer-events-none absolute bottom-2.5 left-2.5 right-2.5 flex flex-wrap items-center justify-between gap-2 text-[11px]">
          <div className="border border-cad-border bg-cad-panel/90 px-2.5 py-1 font-mono text-cad-muted">
            {simplified ? (
              <span>Drag: Orbit · Right-drag: Pan · Scroll: Zoom</span>
            ) : loadedGeometryStats ? (
              <span>
                Vertices: {loadedGeometryStats.vertexCount.toLocaleString()} | Faces:{" "}
                {loadedGeometryStats.faceCount.toLocaleString()} | Colors:{" "}
                {loadedGeometryStats.hasVertexColors ? "RGB" : "Uniform"}
                {loadedGeometryStats.isPointCloud && displayMode !== "points"
                  ? " | Point cloud (no triangles)"
                  : ""}
              </span>
            ) : (
              <span>Left-drag: Orbit | Right-drag: Pan | Scroll: Zoom</span>
            )}
          </div>

          {!simplified && artifact && (
            <div className="border border-cad-border bg-cad-panel/90 px-2.5 py-1 font-mono text-cad-muted">
              Frame: {artifact.coordinateFrame ?? "unknown"} | Scale:{" "}
              {artifact.scaleCalibrated ? "calibrated" : "uncalibrated (arbitrary)"}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
