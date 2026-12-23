"use client";

import { Canvas, useThree } from "@react-three/fiber";
import { useEffect, useId, useMemo, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { useT } from "@/lib/i18n/client";

// Proportions schématiques : la scène n'est pas à l'échelle de l'équipement.
const LENGTH = 6;
const R_HOT = 0.32;
const R_COLD = 0.75;
// Viridis : perceptuellement uniforme, lisible en cas de daltonisme et en niveaux de gris.
export const VIRIDIS = ["#440154", "#3b528b", "#21918c", "#5ec962", "#fde725"];

export function colorAt(f: number): THREE.Color {
  const g = Math.min(1, Math.max(0, f)) * (VIRIDIS.length - 1);
  const i = Math.min(VIRIDIS.length - 2, Math.floor(g));
  return new THREE.Color(VIRIDIS[i]).lerp(
    new THREE.Color(VIRIDIS[i + 1]),
    g - i,
  );
}

/** Valeur du profil à la fraction f ∈ [0, 1] de la longueur (interpolation linéaire). */
function valueAt(profile: number[], f: number): number {
  const g = f * (profile.length - 1);
  const i = Math.min(profile.length - 2, Math.floor(g));
  return profile[i] + (profile[i + 1] - profile[i]) * (g - i);
}

type Scale = { lo: number; hi: number };
const normalize = (v: number, { lo, hi }: Scale) =>
  hi === lo ? 0.5 : (v - lo) / (hi - lo);

function Tube({
  radius,
  profile,
  scale,
  opacity,
}: {
  radius: number;
  profile: number[];
  scale: Scale;
  opacity: number;
}) {
  const geometry = useMemo(() => {
    const g = new THREE.CylinderGeometry(radius, radius, LENGTH, 48, 96, true);
    const position = g.attributes.position;
    const colors = new Float32Array(position.count * 3);
    for (let i = 0; i < position.count; i++) {
      // Le cylindre est vertical : y va de -L/2 (entrée du chaud, x = 0) à +L/2 (x = L).
      const c = colorAt(
        normalize(
          valueAt(profile, (position.getY(i) + LENGTH / 2) / LENGTH),
          scale,
        ),
      );
      colors.set([c.r, c.g, c.b], i * 3);
    }
    g.setAttribute("color", new THREE.BufferAttribute(colors, 3));
    return g;
  }, [radius, profile, scale]);
  useEffect(() => () => geometry.dispose(), [geometry]);
  return (
    <mesh geometry={geometry} rotation={[0, 0, -Math.PI / 2]}>
      {/* Matériau non éclairé : la couleur affichée est exactement celle de la légende. */}
      <meshBasicMaterial
        vertexColors
        side={THREE.DoubleSide}
        transparent={opacity < 1}
        opacity={opacity}
        depthWrite={opacity === 1}
      />
    </mesh>
  );
}

function Arrow({
  x,
  y,
  towards,
  color,
}: {
  x: number;
  y: number;
  towards: 1 | -1;
  color: THREE.Color;
}) {
  return (
    <mesh position={[x, y, 0]} rotation={[0, 0, (-towards * Math.PI) / 2]}>
      <coneGeometry args={[0.14, 0.4, 24]} />
      <meshBasicMaterial color={color} />
    </mesh>
  );
}

/** Rotation à la souris ou au doigt ; pas de zoom à la molette, qui volerait le défilement de la page. */
export function Controls({ rotate = true }: { rotate?: boolean }) {
  const { camera, gl, invalidate } = useThree();
  useEffect(() => {
    const controls = new OrbitControls(camera, gl.domElement);
    controls.enableZoom = false;
    controls.enablePan = false;
    controls.enableRotate = rotate;
    controls.addEventListener("change", () => invalidate());
    return () => controls.dispose();
  }, [camera, gl, invalidate, rotate]);
  return null;
}

export default function Exchanger3D({
  x,
  hot,
  cold,
}: {
  x: number[];
  hot: number[];
  cold: number[];
}) {
  const id = useId();
  const n = x.length;
  const [index, setIndex] = useState(0);
  const scale = useMemo(
    () => ({ lo: Math.min(...hot, ...cold), hi: Math.max(...hot, ...cold) }),
    [hot, cold],
  );
  const f = n > 1 ? index / (n - 1) : 0;
  const { t, fmt } = useT();
  const at = t("x = {x} m : fluide chaud {hot} K, fluide froid {cold} K", {
    x: fmt(x[index]),
    hot: fmt(hot[index]),
    cold: fmt(cold[index]),
  });
  const summary =
    t(
      "Vue 3D schématique de l'échangeur contre-courant, longueur {L} m. Le fluide chaud (tube central) entre à gauche à {hotIn} K et sort à droite à {hotOut} K ; le fluide froid (enveloppe) entre à droite à {coldIn} K et sort à gauche à {coldOut} K.",
      {
        L: fmt(x[n - 1]),
        hotIn: fmt(hot[0]),
        hotOut: fmt(hot[n - 1]),
        coldIn: fmt(cold[n - 1]),
        coldOut: fmt(cold[0]),
      },
    );
  return (
    <div className="flex flex-col gap-4">
      <p className="text-text-muted">
        {t(
          "Représentation schématique, proportions non à l'échelle : tube central = fluide chaud, enveloppe = fluide froid. Les couleurs suivent le profil calculé. Contre-courant : le chaud entre à gauche (x = 0), le froid à droite (x = L). Faites glisser la vue pour la tourner.",
        )}
      </p>
      <div
        role="img"
        aria-label={summary}
        className="h-72 w-full overflow-hidden rounded-md border border-border-subtle bg-bg"
      >
        <Canvas
          frameloop="demand"
          camera={{ position: [0, 2.4, 7.5], fov: 40 }}
          fallback={
            <p className="p-4">
              {t(
                "La vue 3D n'est pas disponible dans ce navigateur (WebGL désactivé). Le profil reste lisible dans le graphique et son tableau ci-dessus.",
              )}
            </p>
          }
        >
          <Controls />
          <Tube radius={R_HOT} profile={hot} scale={scale} opacity={1} />
          <Tube radius={R_COLD} profile={cold} scale={scale} opacity={0.4} />
          <Arrow
            x={-LENGTH / 2 - 0.45}
            y={0}
            towards={1}
            color={colorAt(normalize(hot[0], scale))}
          />
          <Arrow
            x={LENGTH / 2 + 0.45}
            y={(R_HOT + R_COLD) / 2}
            towards={-1}
            color={colorAt(normalize(cold[n - 1], scale))}
          />
          <mesh
            position={[f * LENGTH - LENGTH / 2, 0, 0]}
            rotation={[0, Math.PI / 2, 0]}
          >
            <torusGeometry args={[R_COLD + 0.06, 0.035, 12, 64]} />
            <meshBasicMaterial color="#e6edf7" />
          </mesh>
        </Canvas>
      </div>
      <div>
        <p className="mb-1 text-sm">
          {t("Échelle de couleur (commune aux deux fluides)")}
        </p>
        <div
          aria-hidden="true"
          className="h-3 w-full max-w-md rounded-sm"
          style={{
            background: `linear-gradient(to right, ${VIRIDIS.join(", ")})`,
          }}
        />
        <p className="tabular flex max-w-md justify-between text-sm">
          <span>{t("{v} K (violet)", { v: fmt(scale.lo) })}</span>
          <span>{t("{v} K (jaune)", { v: fmt(scale.hi) })}</span>
        </p>
      </div>
      <div className="flex max-w-md flex-col gap-1">
        <label htmlFor={`${id}-x`} className="text-sm font-medium">
          {t("Position le long de l'échangeur")}
        </label>
        <input
          id={`${id}-x`}
          type="range"
          min={0}
          max={n - 1}
          value={index}
          aria-valuetext={at}
          aria-describedby={`${id}-readout`}
          onChange={(e) => setIndex(Number(e.target.value))}
        />
        <p id={`${id}-readout`} className="tabular text-sm">
          {at}
        </p>
      </div>
    </div>
  );
}
