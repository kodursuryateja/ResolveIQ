import { useEffect, useRef } from "react";

/**
 * Lightweight 3D "incident constellation" for the sign-in screen.
 *
 * Nodes live on a rotating sphere and are projected to a 2D canvas with real
 * perspective and depth shading. It is deliberately dependency-free: a single
 * requestAnimationFrame loop, capped device-pixel ratio, and it renders a
 * single static frame (no loop) when the visitor prefers reduced motion or the
 * tab is hidden. The canvas is decorative and hidden from assistive tech.
 */

interface Node3D {
  x: number;
  y: number;
  z: number;
  /** 0 = ordinary node, 1 = bright "hub". */
  weight: number;
}

interface Edge {
  a: number;
  b: number;
}

const NODE_COUNT = 46;
const EDGE_DISTANCE = 0.62;
const FOCAL = 620;

function buildNodes(): Node3D[] {
  const nodes: Node3D[] = [];
  // Fibonacci sphere gives an even, deterministic distribution.
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < NODE_COUNT; i += 1) {
    const y = 1 - (i / (NODE_COUNT - 1)) * 2;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const theta = golden * i;
    nodes.push({
      x: Math.cos(theta) * radius,
      y,
      z: Math.sin(theta) * radius,
      // A handful of intentionally brighter hubs.
      weight: i % 11 === 0 ? 1 : i % 5 === 0 ? 0.45 : 0,
    });
  }
  return nodes;
}

function buildEdges(nodes: Node3D[]): Edge[] {
  const edges: Edge[] = [];
  for (let i = 0; i < nodes.length; i += 1) {
    for (let j = i + 1; j < nodes.length; j += 1) {
      const dx = nodes[i].x - nodes[j].x;
      const dy = nodes[i].y - nodes[j].y;
      const dz = nodes[i].z - nodes[j].z;
      if (Math.sqrt(dx * dx + dy * dy + dz * dz) <= EDGE_DISTANCE) {
        edges.push({ a: i, b: j });
      }
    }
  }
  return edges;
}

export function LoginScene({ className }: { className?: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const context = canvas.getContext("2d");
    if (!context) return;

    const nodes = buildNodes();
    const edges = buildEdges(nodes);

    const reduceQuery = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    const coarseQuery = window.matchMedia?.("(pointer: coarse)");
    let reduceMotion = Boolean(reduceQuery?.matches);

    let width = 0;
    let height = 0;
    let dpr = 1;

    const resize = () => {
      dpr = Math.min(window.devicePixelRatio || 1, 2);
      width = canvas.clientWidth;
      height = canvas.clientHeight;
      canvas.width = Math.max(1, Math.round(width * dpr));
      canvas.height = Math.max(1, Math.round(height * dpr));
      context.setTransform(dpr, 0, 0, dpr, 0, 0);
    };

    // Pointer parallax (ignored for touch / reduced motion).
    const pointer = { x: 0, y: 0 };
    const eased = { x: 0, y: 0 };
    const onPointerMove = (event: PointerEvent) => {
      if (reduceMotion || coarseQuery?.matches) return;
      pointer.x = (event.clientX / window.innerWidth) * 2 - 1;
      pointer.y = (event.clientY / window.innerHeight) * 2 - 1;
    };
    const onPointerLeave = () => {
      pointer.x = 0;
      pointer.y = 0;
    };

    const onReducedChange = (event: MediaQueryListEvent) => {
      reduceMotion = event.matches;
      if (reduceMotion) draw(staticAngle);
    };

    let frame = 0;
    const start = performance.now();
    const staticAngle = 0.65;
    let lastTime = start;

    const project = (node: Node3D, yaw: number, pitch: number) => {
      const cosY = Math.cos(yaw);
      const sinY = Math.sin(yaw);
      const cosP = Math.cos(pitch);
      const sinP = Math.sin(pitch);

      const x1 = node.x * cosY - node.z * sinY;
      const z1 = node.x * sinY + node.z * cosY;
      const y1 = node.y * cosP - z1 * sinP;
      const z2 = node.y * sinP + z1 * cosP;

      // Sphere radius in CSS pixels, responsive to the viewport.
      const radius = Math.min(width, height) * 0.34;
      const depth = FOCAL + z2 * radius * 0.9;
      const scale = FOCAL / Math.max(depth, 1);

      return {
        x: width / 2 + x1 * radius * scale,
        y: height / 2 + y1 * radius * scale,
        depth: z2,
        scale,
      };
    };

    const draw = (yaw: number) => {
      context.clearRect(0, 0, width, height);
      if (width === 0 || height === 0) return;

      const pitch = 0.24 + eased.y * 0.16;
      const yawTotal = yaw + eased.x * 0.28;

      const projected = nodes.map((node) => project(node, yawTotal, pitch));

      // Ambient glow behind the card.
      const glow = context.createRadialGradient(
        width / 2,
        height * 0.42,
        0,
        width / 2,
        height * 0.42,
        Math.min(width, height) * 0.55,
      );
      glow.addColorStop(0, "rgba(126, 165, 199, 0.20)");
      glow.addColorStop(0.45, "rgba(126, 165, 199, 0.06)");
      glow.addColorStop(1, "rgba(126, 165, 199, 0)");
      context.fillStyle = glow;
      context.fillRect(0, 0, width, height);

      // Edges first so nodes sit on top.
      for (const edge of edges) {
        const a = projected[edge.a];
        const b = projected[edge.b];
        const depth = (a.depth + b.depth) / 2;
        const visibility = Math.max(0, 1 - Math.abs(depth) * 1.15);
        if (visibility <= 0.04) continue;
        const alpha = visibility * 0.5;
        context.strokeStyle = `rgba(126, 165, 199, ${alpha.toFixed(3)})`;
        context.lineWidth = 0.6 + visibility * 0.7;
        context.beginPath();
        context.moveTo(a.x, a.y);
        context.lineTo(b.x, b.y);
        context.stroke();
      }

      for (let i = 0; i < projected.length; i += 1) {
        const point = projected[i];
        const node = nodes[i];
        const visibility = Math.max(0, 1 - Math.abs(point.depth) * 1.1);
        if (visibility <= 0.03) continue;

        const base = 1.1 + (point.scale - 0.6) * 2.4;
        const radius = Math.max(0.6, base + node.weight * 1.6);
        const alpha = 0.22 + visibility * 0.62 + node.weight * 0.18;

        if (node.weight > 0) {
          const halo = context.createRadialGradient(
            point.x,
            point.y,
            0,
            point.x,
            point.y,
            radius * 5,
          );
          halo.addColorStop(0, `rgba(220, 234, 247, ${(alpha * 0.55).toFixed(3)})`);
          halo.addColorStop(1, "rgba(220, 234, 247, 0)");
          context.fillStyle = halo;
          context.beginPath();
          context.arc(point.x, point.y, radius * 5, 0, Math.PI * 2);
          context.fill();
        }

        context.fillStyle =
          node.weight > 0
            ? `rgba(220, 234, 247, ${Math.min(1, alpha + 0.15).toFixed(3)})`
            : `rgba(126, 165, 199, ${alpha.toFixed(3)})`;
        context.beginPath();
        context.arc(point.x, point.y, radius, 0, Math.PI * 2);
        context.fill();
      }
    };

    const tick = (now: number) => {
      const delta = Math.min(64, now - lastTime);
      lastTime = now;
      // Ease pointer offset for a smooth parallax.
      eased.x += (pointer.x - eased.x) * Math.min(1, delta / 220);
      eased.y += (pointer.y - eased.y) * Math.min(1, delta / 220);
      const angle = (now - start) / 11000 + staticAngle;
      draw(angle);
      frame = window.requestAnimationFrame(tick);
    };

    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("pointermove", onPointerMove, { passive: true });
    document.addEventListener("pointerleave", onPointerLeave);
    reduceQuery?.addEventListener?.("change", onReducedChange);

    const onVisibility = () => {
      if (document.hidden) {
        window.cancelAnimationFrame(frame);
      } else if (!reduceMotion) {
        lastTime = performance.now();
        frame = window.requestAnimationFrame(tick);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);

    if (reduceMotion) {
      draw(staticAngle);
    } else {
      frame = window.requestAnimationFrame(tick);
    }

    return () => {
      window.cancelAnimationFrame(frame);
      window.removeEventListener("resize", resize);
      window.removeEventListener("pointermove", onPointerMove);
      document.removeEventListener("pointerleave", onPointerLeave);
      document.removeEventListener("visibilitychange", onVisibility);
      reduceQuery?.removeEventListener?.("change", onReducedChange);
    };
  }, []);

  return (
    <canvas
      ref={canvasRef}
      aria-hidden
      className={className}
    />
  );
}
