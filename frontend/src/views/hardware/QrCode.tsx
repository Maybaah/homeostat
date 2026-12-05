import QRCode from "qrcode";
import { useMemo } from "react";
import { cn } from "@/lib/utils";

export function QrCode({ value, className }: { value: string; className?: string }) {
  const { size, path } = useMemo(() => {
    const { modules } = QRCode.create(value, { errorCorrectionLevel: "M" });
    let d = "";
    for (let row = 0; row < modules.size; row += 1) {
      for (let col = 0; col < modules.size; col += 1) if (modules.get(row, col)) d += `M${col + 2} ${row + 2}h1v1h-1z`;
    }
    return { size: modules.size + 4, path: d };
  }, [value]);
  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-label={`QR code for ${value}`}
      data-qr={value}
      className={cn("size-36 shrink-0 rounded-tag bg-white text-black", className)}
      shapeRendering="crispEdges"
    >
      <path d={path} fill="currentColor" />
    </svg>
  );
}
