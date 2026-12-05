import type { FridgeAnalysis, FridgeAnalyzeResponse, FridgePath } from "@hackathon418/shared";
import { Camera, Clock, Refrigerator, Upload } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip } from "@/components/ui/tooltip";
import { engine, useHardware, useMode } from "@/data";
import { formatLatency } from "@/lib/format";
import { cn } from "@/lib/utils";
import { EmptyState, SourceBadge } from "@/primitives";
import { cameraUrl } from "./parts";

type Recogniser = "auto" | "claude" | "gemini" | "local";

const PATH_LABEL: Record<FridgePath, string> = {
  "claude-cli": "Claude vision",
  gemini: "Gemini vision",
  "local-clip": "Local CLIP",
  fallback: "Nothing recognised it",
};

async function downscale(file: File, maxSide = 1280): Promise<string> {
  const bitmap = await createImageBitmap(file);
  const scale = Math.min(1, maxSide / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return canvas.toDataURL("image/jpeg", 0.88);
}

export function Fridge() {
  const devices = useHardware();
  const live = useMode() !== "replay";
  const [analysis, setAnalysis] = useState<FridgeAnalysis | null>(null);
  const [shown, setShown] = useState<{ url: string; from: "camera" | "upload" } | null>(null);
  const [busy, setBusy] = useState<"camera" | "upload" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [path, setPath] = useState<Recogniser>("auto");
  const [focus, setFocus] = useState<string | null>(null);
  const input = useRef<HTMLInputElement | null>(null);

  const camera = useMemo(() => {
    const cams = devices.filter((d) => d.kind === "esp32-cam" && cameraUrl(d));
    return cams.find((d) => d.status === "online") ?? cams[0];
  }, [devices]);
  const liveFrame = camera ? cameraUrl(camera) : null;
  const image = shown?.url ?? liveFrame;
  const showingAnalysed = shown !== null && analysis !== null;

  const analyze = async (from: "camera" | "upload", dataUrl?: string) => {
    setBusy(from);
    setError(null);
    try {
      const response = await engine.post<FridgeAnalyzeResponse>(`/fridge/analyze?path=${path}`, dataUrl ? { image: dataUrl } : { useLatestFrame: true });
      setAnalysis(response.analysis);
      setShown({ url: dataUrl ?? response.analysis.imageUrl ?? liveFrame ?? "", from });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "The photo could not be analysed");
    } finally {
      setBusy(null);
    }
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    try {
      const dataUrl = await downscale(file);
      setShown({ url: dataUrl, from: "upload" });
      setAnalysis(null);
      await analyze("upload", dataUrl);
    } catch {
      setError("That file is not an image the browser can read.");
    }
  };

  return (
    <div className="flex h-full min-h-0 flex-col gap-3" data-tour="fridge" data-fridge-path={analysis?.path ?? ""}>
      <div className="grid shrink-0 grid-cols-[minmax(0,13rem)_minmax(0,1fr)] gap-4">
        <div className="relative flex h-60 items-center justify-center overflow-hidden rounded-panel border border-line bg-ground">
          {image ? (
            <div className="relative h-full">
              <img src={image} alt="The fridge photo being analysed" className="block h-full w-auto object-contain" data-tour="fridge-photo" />
              {showingAnalysed &&
                analysis.ingredients.map(
                  (item) =>
                    item.box && (
                      <span
                        key={item.name}
                        aria-hidden
                        className={cn("absolute border", focus === item.name ? "border-2 border-ink" : "border-ink/50")}
                        style={{
                          left: `${item.box.x * 100}%`,
                          top: `${item.box.y * 100}%`,
                          width: `${item.box.w * 100}%`,
                          height: `${item.box.h * 100}%`,
                        }}
                      />
                    ),
                )}
            </div>
          ) : (
            <Refrigerator className="size-8 text-ink-3" aria-hidden />
          )}
        </div>

        <div className="flex min-w-0 flex-col gap-2">
          <p className="text-label text-ink-2">
            {image
              ? shown?.from === "upload"
                ? "Your uploaded photo."
                : `Latest frame from ${camera?.label ?? "the camera"}${camera?.simulated ? " (a real photo replayed by the simulator)" : ""}.`
              : "No camera frame yet. Set up the ESP32-CAM or its simulator, or upload a photo of an open fridge."}
          </p>
          <div className="flex flex-wrap gap-2">
            <Tooltip content={live ? (liveFrame ? "Send the newest camera frame to the recogniser" : "No camera has posted a frame yet") : "This needs the engine."}>
              <span>
                <Button variant="primary" data-action="analyze-frame" disabled={!live || !liveFrame || busy !== null} onClick={() => void analyze("camera")}>
                  <Camera />
                  {busy === "camera" ? "Looking" : "Analyze camera frame"}
                </Button>
              </span>
            </Tooltip>
            <Tooltip content={live ? "Use a photo from this computer" : "This needs the engine."}>
              <span>
                <Button data-action="upload-photo" disabled={!live || busy !== null} onClick={() => input.current?.click()}>
                  <Upload />
                  {busy === "upload" ? "Looking" : "Upload a photo"}
                </Button>
              </span>
            </Tooltip>
            <input
              ref={input}
              type="file"
              accept="image/*"
              className="sr-only"
              tabIndex={-1}
              aria-label="Fridge photo"
              onChange={(event) => {
                void onFile(event.target.files?.[0]);
                event.target.value = "";
              }}
            />
          </div>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span className="text-meta text-ink-3">Recogniser</span>
            <ToggleGroup type="single" className="h-8" value={path} onValueChange={(value) => value && setPath(value as Recogniser)} aria-label="Recogniser">
              <ToggleGroupItem value="auto" className="text-meta whitespace-nowrap" title="Best available: Claude, then Gemini, then local">
                Auto
              </ToggleGroupItem>
              <ToggleGroupItem value="claude" className="text-meta whitespace-nowrap">
                Claude
              </ToggleGroupItem>
              <ToggleGroupItem value="gemini" className="text-meta whitespace-nowrap">
                Gemini
              </ToggleGroupItem>
              <ToggleGroupItem value="local" className="text-meta whitespace-nowrap">
                Local
              </ToggleGroupItem>
            </ToggleGroup>
          </div>
          {analysis && (
            <div className="flex flex-wrap items-center gap-2" data-tour="fridge-path">
              <span className="inline-flex h-6 items-center rounded-tag border border-ink px-1.5 text-meta font-semibold text-ink">
                {PATH_LABEL[analysis.path]}
              </span>
              <SourceBadge source={analysis.source} size="full" className="max-w-full" />
              <span className="readout text-meta text-ink-2">{formatLatency(analysis.latencyMs)}</span>
            </div>
          )}
          {analysis?.note && <p className="text-meta text-ink-3">{analysis.note}</p>}
          {error && <p className="text-label text-crit">{error}</p>}
        </div>
      </div>

      {analysis ? (
        <>
          <div className="flex shrink-0 flex-wrap gap-1.5" data-tour="fridge-ingredients">
            {analysis.ingredients.length === 0 && <p className="text-label text-ink-2">Nothing in the photo was recognised with enough confidence.</p>}
            {analysis.ingredients.map((item) => (
              <span
                key={item.name}
                data-ingredient={item.name}
                onMouseEnter={() => setFocus(item.name)}
                onMouseLeave={() => setFocus(null)}
                className="relative inline-flex h-8 items-center gap-2 overflow-hidden rounded-tag border border-line-strong px-2 text-label text-ink"
              >
                {item.name}
                <span className="readout text-meta text-ink-2">{Math.round(item.confidence * 100)}%</span>
                <span aria-hidden className="absolute bottom-0 left-0 h-0.5 bg-ink" style={{ width: `${item.confidence * 100}%` }} />
              </span>
            ))}
          </div>

          <div className="scroll-quiet flex min-h-0 flex-1 flex-col gap-2 overflow-y-auto" data-tour="fridge-dishes">
            {analysis.dishes.length === 0 && (
              <p className="text-label text-ink-2">No recipe in the bundled set uses enough of these. Try a photo with more of the shelves visible.</p>
            )}
            {analysis.dishes.map((dish) => (
              <article key={dish.name} data-dish={dish.name} className="rounded-panel border border-line p-3">
                <header className="flex items-baseline gap-3">
                  <h3 className="min-w-0 flex-1 truncate text-title font-semibold text-ink">{dish.name}</h3>
                  {dish.minutes !== undefined && (
                    <span className="readout inline-flex shrink-0 items-center gap-1 text-label text-ink-2">
                      <Clock className="size-3.5 self-center" aria-hidden />
                      {Math.round(dish.minutes)} min
                    </span>
                  )}
                </header>
                <p className="mt-1 text-label text-ink-2">
                  <span className="text-ink">Uses</span> {dish.uses.join(", ") || "nothing seen"}
                  {dish.missing.length > 0 && (
                    <>
                      . <span className="text-ink">Still needs</span> {dish.missing.join(", ")}
                    </>
                  )}
                  .
                </p>
                {dish.steps && dish.steps.length > 0 && (
                  <details className="mt-1.5">
                    <summary className="cursor-pointer text-label font-medium text-ink">{dish.steps.length} steps</summary>
                    <ol className="mt-1 flex list-decimal flex-col gap-1 pl-5 text-label text-ink-2">
                      {dish.steps.map((step, index) => (
                        <li key={index}>{step}</li>
                      ))}
                    </ol>
                  </details>
                )}
              </article>
            ))}
          </div>
        </>
      ) : (
        <EmptyState
          icon={Refrigerator}
          title="Ingredients and dish ideas appear here"
          body="Auto sends the photo to the best available recogniser: Claude through the Claude Code CLI, then Gemini through the Worker, then a local CLIP model with a bundled recipe set. The badge says which one answered."
          className="min-h-0 flex-1"
        />
      )}
    </div>
  );
}
