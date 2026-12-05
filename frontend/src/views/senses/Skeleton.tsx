import type { CsiPose, Keypoint } from "@hackathon418/shared";
import { useCallback, useRef } from "react";
import { cn } from "@/lib/utils";
import { useCanvas, type CanvasFrame } from "@/primitives";

function frameAt(pose: CsiPose, seconds: number): Keypoint[] {
  const frames = pose.frames;
  if (!frames || frames.length < 2) return pose.keypoints;
  const position = (seconds * (pose.fps ?? 4)) % frames.length;
  const a = frames[Math.floor(position)];
  const b = frames[(Math.floor(position) + 1) % frames.length];
  const k = position - Math.floor(position);
  return a.map((point, i) => ({ ...point, x: point.x + ((b[i]?.x ?? point.x) - point.x) * k, y: point.y + ((b[i]?.y ?? point.y) - point.y) * k }));
}

export function Skeleton({ pose, className }: { pose: CsiPose; className?: string }) {
  const poseRef = useRef(pose);
  poseRef.current = pose;
  const startRef = useRef(performance.now());

  const draw = useCallback(({ ctx, width, height, tokens }: CanvasFrame) => {
    const current = poseRef.current;
    const points = frameAt(current, (performance.now() - startRef.current) / 1000);
    const size = Math.min(width, height);
    const ox = (width - size) / 2;
    const oy = (height - size) / 2;
    const px = (p: Keypoint) => ox + p.x * size;
    const py = (p: Keypoint) => oy + p.y * size;
    ctx.lineCap = "round";
    ctx.lineWidth = Math.max(2, size / 40);
    ctx.strokeStyle = tokens.domain.radio;
    ctx.beginPath();
    for (const [a, b] of current.edges) {
      if (!points[a] || !points[b]) continue;
      ctx.moveTo(px(points[a]), py(points[a]));
      ctx.lineTo(px(points[b]), py(points[b]));
    }
    ctx.stroke();
    ctx.fillStyle = tokens.ink;
    for (const p of points) {
      ctx.beginPath();
      ctx.arc(px(p), py(p), Math.max(1.5, size / 60), 0, Math.PI * 2);
      ctx.fill();
    }
  }, []);

  const canvasRef = useCanvas(draw, true);
  const synthetic = pose.source.kind === "synthetic" || pose.kind === "prior";
  return (
    <div
      role="img"
      aria-label={pose.label}
      className={cn("relative h-full min-h-0 overflow-hidden rounded-[3px] border", synthetic ? "hatch border-dashed border-ink-3" : "border-line", className)}
    >
      <canvas ref={canvasRef} className="absolute inset-0 size-full" />
    </div>
  );
}
