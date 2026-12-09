import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";

function CameraControls() {
  const { camera, gl } = useThree();
  const controlsRef = useRef<OrbitControls | null>(null);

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

  return null;
}

export function Viewport3D({
  sparsePoints,
  meshCount,
}: {
  sparsePoints?: number | null;
  meshCount?: number;
}) {
  return (
    <div className="relative flex h-[480px] w-full flex-col border border-cad-border bg-[#101216]">
      <div className="flex items-center justify-between border-b border-cad-border bg-cad-panel px-3 py-1.5 text-xs">
        <span className="font-semibold text-cad-muted uppercase">3D Engineering Viewport</span>
        <span className="font-mono text-[11px] text-cad-muted">
          Left-drag: Orbit | Right-drag: Pan | Scroll: Zoom
        </span>
      </div>

      <div className="relative flex-1">
        <Canvas camera={{ position: [4, 3, 4], fov: 45 }}>
          <color attach="background" args={["#101216"]} />
          <ambientLight intensity={0.6} />
          <directionalLight position={[5, 8, 5]} intensity={0.8} />
          <gridHelper args={[10, 20, "#3b4252", "#22262e"]} />
          <axesHelper args={[1.5]} />
          <CameraControls />
        </Canvas>

        <div className="pointer-events-none absolute bottom-3 left-3 border border-cad-border bg-cad-panel/90 px-3 py-2 font-mono text-[11px] text-cad-muted">
          <div>Origin: (0, 0, 0) | Grid: 10 x 10 units</div>
          <div>
            {sparsePoints
              ? `Sparse SfM points recorded: ${sparsePoints} | Meshes: ${meshCount ?? 0}`
              : "No 3D geometry loaded in viewport yet. Interactive mesh streaming will connect in Step 11+."}
          </div>
        </div>
      </div>
    </div>
  );
}
