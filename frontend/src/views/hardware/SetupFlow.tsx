import type { CalibrationState, HardwareDevice, RegisterDeviceResponse } from "@hackathon418/shared";
import { Check, Mic, RotateCcw } from "lucide-react";
import { motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { engine, useHardware, useMode, usePeople, useRooms } from "@/data";
import { parseTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { layoutTransition } from "@/motion";
import { PersonChip, SourceBadge } from "@/primitives";
import { isNodeDevice, KINDS, setupContext, simulatorCommand, type KindInfo, type SetupKind } from "./deviceKinds";
import { clockOf, CodeBlock, LiveReading, Readout, StatusTag } from "./parts";
import { QrCode } from "./QrCode";

const NEEDS_ENGINE = "This needs the engine. The page is showing a recorded replay.";
const MIC_ID = "laptop-mic";
const MIC_SOURCE = { kind: "browser", name: "This laptop's microphone", note: "The level is computed in this tab. Audio never leaves it." } as const;

const STEPS = ["Prepare", "First contact", "Room", "Calibrate", "Live readings"] as const;

function matchesKind(device: HardwareDevice, kind: SetupKind): boolean {
  if (kind === "power-meter") return device.kind === "power-meter" || device.kind === "smart-plug";
  if (kind === "phone-mic") return isNodeDevice(device);
  return device.kind === kind;
}

function useMicLevel() {
  const [level, setLevel] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const cleanup = useRef<(() => void) | null>(null);

  const stop = useCallback(() => {
    cleanup.current?.();
    cleanup.current = null;
    setLevel(null);
  }, []);

  const start = useCallback(async (): Promise<boolean> => {
    if (cleanup.current) return true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const context = new AudioContext();
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      context.createMediaStreamSource(stream).connect(analyser);
      const buffer = new Float32Array(analyser.fftSize);
      const timer = setInterval(() => {
        analyser.getFloatTimeDomainData(buffer);
        let sum = 0;
        for (const sample of buffer) sum += sample * sample;
        const db = 20 * Math.log10(Math.sqrt(sum / buffer.length) + 1e-6);
        setLevel(Math.max(0, Math.min(1, (db + 70) / 60)));
      }, 100);
      cleanup.current = () => {
        clearInterval(timer);
        for (const track of stream.getTracks()) track.stop();
        void context.close();
      };
      setError(null);
      setLevel(0);
      return true;
    } catch {
      setError("The browser did not allow the microphone. Allow it in the address bar and try again.");
      return false;
    }
  }, []);

  useEffect(() => stop, [stop]);
  return { level, error, start, stop };
}

function Stepper({ step, reached, kind, onStep }: { step: number; reached: number; kind: KindInfo; onStep: (step: number) => void }) {
  return (
    <ol data-tour="setup-stepper" className="relative flex shrink-0 items-stretch gap-1 border-b border-line">
      <li
        aria-hidden
        data-progress={step}
        className="pointer-events-none absolute -bottom-px left-0 h-0.5 bg-ink transition-[width] duration-[240ms] ease-instrument"
        style={{ width: `calc((100% + 0.25rem) * ${(step + 1) / STEPS.length} - 0.25rem)` }}
      />
      {STEPS.map((label, index) => {
        const skipped = index === 3 && !kind.calibrates;
        const done = index < step && !skipped;
        const current = index === step;
        return (
          <li key={label} className="min-w-0 flex-1">
            <button
              type="button"
              disabled={index > reached || skipped}
              aria-current={current ? "step" : undefined}
              data-step={index}
              data-state={current ? "current" : done ? "done" : skipped ? "skipped" : "todo"}
              onClick={() => onStep(index)}
              className={cn(
                "flex w-full items-center gap-2 border-b-2 border-transparent px-1 pt-1 pb-2 text-left text-label font-medium disabled:cursor-default",
                current ? "text-ink" : done ? "text-ink-2" : "text-ink-3",
                !current && index <= reached && !skipped && "hover:text-ink",
              )}
            >
              <span
                className={cn(
                  "readout grid size-6 shrink-0 place-items-center rounded-full border text-meta transition-colors duration-[240ms] ease-instrument",
                  done ? "border-ink bg-ink text-ink-inverse" : current ? "border-ink text-ink" : "border-line-strong",
                )}
              >
                {done ? <Check className="size-3.5" /> : index + 1}
              </span>
              <span className={cn("min-w-0 truncate", skipped && "line-through")} title={skipped ? "Not needed for this device" : undefined}>
                {label}
              </span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

export function SetupFlow() {
  const devices = useHardware();
  const rooms = useRooms();
  const people = usePeople();
  const mode = useMode();
  const live = mode !== null && mode !== "replay";
  const ctx = useMemo(setupContext, []);

  const [kindId, setKindId] = useState<SetupKind>("ble-scanner");
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [deviceId, setDeviceId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [waitedS, setWaitedS] = useState(0);
  const [walker, setWalker] = useState<string | null>(null);
  const [calibration, setCalibration] = useState<CalibrationState | null>(null);
  const [fit, setFit] = useState<{ samples?: number; fitted?: boolean } | null>(null);
  const snapshot = useRef<Map<string, string> | null>(null);
  const body = useRef<HTMLDivElement | null>(null);
  const direction = useRef(1);
  const stepRef = useRef(0);
  const mic = useMicLevel();

  const kind = KINDS.find((k) => k.id === kindId)!;
  const candidates = useMemo(() => devices.filter((device) => matchesKind(device, kindId)), [devices, kindId]);
  const device = deviceId ? devices.find((d) => d.id === deviceId) : undefined;
  const person = walker ?? people[0]?.id ?? null;

  const go = useCallback((next: number) => {
    body.current?.scrollTo({ top: 0 });
    setError(null);
    direction.current = next >= stepRef.current ? 1 : -1;
    stepRef.current = next;
    setStep(next);
    setReached((prev) => Math.max(prev, next));
  }, []);

  const restart = useCallback(
    (next: SetupKind) => {
      setKindId(next);
      direction.current = -1;
      stepRef.current = 0;
      setStep(0);
      setReached(0);
      setDeviceId(null);
      setError(null);
      setCalibration(null);
      setFit(null);
      snapshot.current = null;
      mic.stop();
    },
    [mic],
  );

  useEffect(() => {
    if (step !== 1) return;
    if (!snapshot.current) snapshot.current = new Map(devices.map((d) => [d.id, d.status]));
    setWaitedS(0);
    const timer = setInterval(() => setWaitedS((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [step]);

  useEffect(() => {
    if (step !== 1 || deviceId || kindId === "microphone" || !snapshot.current) return;
    const before = snapshot.current;
    const arrived = candidates.find((d) => {
      const was = before.get(d.id);
      return d.status === "online" && was !== "online" && was !== "calibrating";
    });
    if (arrived) setDeviceId(arrived.id);
  }, [candidates, step, deviceId, kindId]);

  useEffect(() => {
    if (step !== 1 || !deviceId) return;
    const timer = setTimeout(() => go(2), 1400);
    return () => clearTimeout(timer);
  }, [step, deviceId, go]);

  useEffect(() => {
    if (kindId !== "microphone" || mic.level === null || !live) return;
    const beat = setInterval(() => {
      void engine.post("/hardware/register", { id: MIC_ID, kind: "microphone" }).catch(() => {});
    }, 8000);
    return () => clearInterval(beat);
  }, [kindId, mic.level === null, live]);

  useEffect(() => {
    if (step !== 3 || !calibration?.active) return;
    const poll = setInterval(() => {
      void engine.get<CalibrationState>("/hardware/calibration").then(setCalibration, () => {});
    }, 1000);
    return () => clearInterval(poll);
  }, [step, calibration?.active]);

  const heartbeat = useMemo(
    () => candidates.filter((d) => d.lastSeen).sort((a, b) => parseTime(b.lastSeen!) - parseTime(a.lastSeen!))[0] ?? null,
    [candidates],
  );

  const fail = (cause: unknown) => setError(cause instanceof Error ? cause.message : "The engine refused the request");

  const enableMic = async () => {
    if (!(await mic.start())) return;
    try {
      const response = await engine.post<RegisterDeviceResponse>("/hardware/register", {
        id: MIC_ID,
        kind: "microphone",
        label: "This laptop's microphone",
        firmware: "browser",
        capabilities: ["audio-level", "sound-events"],
      });
      setDeviceId(response.device.id);
    } catch (cause) {
      fail(cause);
    }
  };

  const assign = async (room: string) => {
    if (!deviceId) return;
    try {
      await engine.patch(`/hardware/devices/${encodeURIComponent(deviceId)}`, { room });
      go(kind.calibrates ? 3 : 4);
    } catch (cause) {
      fail(cause);
    }
  };

  const markRoom = async (room: string) => {
    if (!person) return;
    try {
      setCalibration(await engine.post<CalibrationState>("/hardware/calibration", { person, room }));
      setError(null);
      void engine.post("/presence/calibrate", { action: "start", room }).catch(() => {});
    } catch (cause) {
      fail(cause);
    }
  };

  const finishWalk = async () => {
    try {
      setCalibration(await engine.post<CalibrationState>("/hardware/calibration/stop"));
      const fitted = await engine.post<{ samples?: number; fitted?: boolean }>("/presence/calibrate", { action: "stop" }).catch(() => null);
      setFit(fitted);
      go(4);
    } catch (cause) {
      fail(cause);
    }
  };

  const roomName = (id: string | null | undefined) => rooms.find((room) => room.id === id)?.name ?? id ?? "no room yet";
  const scanners = useMemo(
    () => [...new Set(Object.values(calibration?.fingerprints ?? {}).flatMap((row) => Object.keys(row)))].sort(),
    [calibration],
  );

  return (
    <div data-tour="setup-flow" data-setup-step={step} data-setup-device={deviceId ?? ""} className="flex h-full min-h-0 flex-col gap-3">
      <div className="flex shrink-0 flex-wrap gap-1.5" role="radiogroup" aria-label="Device to set up">
        {KINDS.map((item) => (
          <button
            key={item.id}
            type="button"
            role="radio"
            aria-checked={item.id === kindId}
            data-kind={item.id}
            onClick={() => restart(item.id)}
            className={cn(
              "inline-flex h-9 items-center gap-2 rounded-control border px-3 text-label font-medium transition-colors duration-100",
              item.id === kindId ? "border-ink bg-ink text-ink-inverse" : "border-line-strong text-ink-2 hover:bg-hover hover:text-ink",
            )}
          >
            <item.icon className="size-4" aria-hidden />
            {item.short ?? item.label}
          </button>
        ))}
      </div>

      <Stepper step={step} reached={reached} kind={kind} onStep={go} />

      <div ref={body} className="scroll-quiet min-h-0 flex-1 overflow-x-hidden overflow-y-auto pr-1">
        <motion.div
          key={`${kindId}:${step}`}
          data-step-body={step}
          initial={{ opacity: 0, x: direction.current * 16 }}
          animate={{ opacity: 1, x: 0 }}
          transition={layoutTransition}
        >
        {step === 0 && (
          <div className="flex flex-col gap-3">
            <ol className="flex flex-col gap-3">
              {kind.instructions(ctx).map((item, index) => (
                <li key={item.title} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-3">
                  <span className="readout pt-0.5 text-label text-ink-3">{index + 1}</span>
                  <div className="flex min-w-0 flex-col gap-1.5">
                    <p className="text-label text-ink-2">
                      <span className="font-semibold text-ink">{item.title}.</span> {item.body}
                    </p>
                    {item.qr ? (
                      <div className="flex items-start gap-3">
                        <QrCode value={item.qr} />
                        {item.code && <CodeBlock code={item.code} label={item.title.toLowerCase()} className="min-w-0 flex-1" />}
                      </div>
                    ) : (
                      item.code && <CodeBlock code={item.code} label={item.title.toLowerCase()} />
                    )}
                  </div>
                </li>
              ))}
            </ol>
            {kind.simulator && (
              <div className="flex flex-col gap-1.5 border-t border-line-soft pt-3">
                <p className="text-label text-ink-2">
                  <span className="font-semibold text-ink">No board on the table?</span> Its simulator posts to the same route and is
                  labelled synthetic everywhere.
                </p>
                <CodeBlock code={simulatorCommand(ctx, kind.simulator)} label="simulator command" />
              </div>
            )}
            <div>
              <Button variant="primary" data-action="next" onClick={() => go(1)}>
                {kindId === "microphone" ? "Next: allow the microphone" : "Next: wait for first contact"}
              </Button>
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="flex flex-col gap-4">
            {device ? (
              <div data-contact="yes" className="flex flex-col gap-1">
                <p className="text-title font-semibold text-ink">{device.label} said hello</p>
                <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-label text-ink-2">
                  <span className="readout text-ink">{device.id}</span>
                  <StatusTag status={device.status} />
                  <span>first seen {clockOf(device.firstSeen)}</span>
                  {device.firmware && <span className="readout">{device.firmware}</span>}
                  <SourceBadge source={device.source} size="tag" />
                </p>
              </div>
            ) : kindId === "microphone" ? (
              <div className="flex flex-col items-start gap-3">
                <p className="max-w-[60ch] text-body text-ink-2">
                  The browser asks once. After that this tab measures the sound level and registers the laptop as a microphone.
                </p>
                <Button variant="primary" data-action="enable-mic" disabled={!live} title={live ? undefined : NEEDS_ENGINE} onClick={() => void enableMic()}>
                  <Mic />
                  Allow the microphone
                </Button>
                {mic.error && <p className="text-label text-crit">{mic.error}</p>}
              </div>
            ) : (
              <div data-contact="waiting" className="flex flex-col gap-2">
                <p className="text-title font-semibold text-ink">Waiting for a {kind.label} to say hello</p>
                <p className="text-label text-ink-2">
                  {live ? (
                    <>
                      Listening on <span className="readout text-ink">{kind.route}</span> for{" "}
                      <span className="readout text-ink">{waitedS} s</span>.{" "}
                      {kindId === "phone-mic" ? "Tap Start listening on the phone now." : "Power the board now."} This step completes by itself
                      when its first post arrives.
                    </>
                  ) : (
                    NEEDS_ENGINE
                  )}
                </p>
                {live && (
                  <div data-waiting-indicator className="grid grid-cols-3 gap-6 border-y border-line-soft py-3">
                    <Readout label="Waiting" value={`${Math.floor(waitedS / 60)}:${String(waitedS % 60).padStart(2, "0")}`} unit="min:s" />
                    <Readout
                      label="Last heartbeat"
                      value={heartbeat ? clockOf(heartbeat.lastSeen) : "none"}
                      unit={heartbeat ? heartbeat.id : "so far"}
                    />
                    <Readout label="Known on this route" value={candidates.length} unit={candidates.length === 1 ? "device" : "devices"} />
                  </div>
                )}
                {kind.simulator && live && <CodeBlock code={simulatorCommand(ctx, kind.simulator)} label="simulator command" />}
              </div>
            )}

            {!device && kindId !== "microphone" && candidates.length > 0 && (
              <div className="flex flex-col gap-2 border-t border-line-soft pt-3">
                <p className="text-label text-ink-2">Or continue with one the engine already knows:</p>
                <div className="flex flex-wrap gap-2">
                  {candidates.map((d) => (
                    <Button key={d.id} size="sm" data-known={d.id} onClick={() => setDeviceId(d.id)}>
                      {d.id}
                      <span className="text-ink-3">{d.status}</span>
                    </Button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {step === 2 && (
          <div className="flex flex-col gap-3">
            <p className="text-body text-ink-2">
              Which room is <span className="font-semibold text-ink">{device?.label ?? deviceId}</span> in? Its readings count as
              evidence for that room.
            </p>
            <div className="flex flex-wrap gap-2" data-tour="setup-rooms">
              {rooms.map((room) => (
                <Button
                  key={room.id}
                  data-room={room.id}
                  variant={device?.room === room.id ? "primary" : "outline"}
                  disabled={!live}
                  onClick={() => void assign(room.id)}
                >
                  {room.name}
                </Button>
              ))}
            </div>
            {device?.room && (
              <div>
                <Button variant="quiet" onClick={() => go(kind.calibrates ? 3 : 4)}>
                  Keep {roomName(device.room)}
                </Button>
              </div>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="flex flex-col gap-3" data-tour="ble-calibration">
            <p className="text-label text-ink-2">
              Carry the phone the scanners know. Stand in a room, press its name, walk around it for a few seconds, then do the next
              room. Each scanner's mean signal per room becomes that room's fingerprint.
            </p>
            <div className="grid grid-cols-[minmax(0,5fr)_minmax(0,6fr)] gap-5">
              <div className="flex flex-col gap-2.5">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="text-label text-ink-2">Walking</span>
                  {people.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      aria-pressed={p.id === person}
                      disabled={calibration?.active}
                      onClick={() => setWalker(p.id)}
                      className={cn(
                        "rounded-control border py-0.5 pr-2.5 pl-0.5 transition-colors duration-100",
                        p.id === person ? "border-ink" : "border-line-strong opacity-60 hover:opacity-100",
                      )}
                    >
                      <PersonChip person={p} size="sm" />
                    </button>
                  ))}
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {rooms.map((room) => {
                    const samples = calibration?.counts[room.id] ?? 0;
                    const here = calibration?.active && calibration.room === room.id;
                    return (
                      <Button
                        key={room.id}
                        size="sm"
                        className="text-label"
                        data-walk={room.id}
                        variant={here ? "primary" : "outline"}
                        disabled={!live || !person}
                        onClick={() => void markRoom(room.id)}
                      >
                        {room.name}
                        {samples > 0 && <span className={cn("readout", here ? "text-ink-inverse" : "text-ink-3")}>{samples}</span>}
                      </Button>
                    );
                  })}
                </div>
                <div className="flex gap-2">
                  <Button
                    variant="primary"
                    data-action="finish-walk"
                    disabled={!calibration || Object.keys(calibration.fingerprints).length === 0}
                    onClick={() => void finishWalk()}
                  >
                    Save the fingerprints
                  </Button>
                  <Button variant="quiet" onClick={() => go(4)}>
                    Skip
                  </Button>
                </div>
              </div>
              {calibration && Object.keys(calibration.fingerprints).length > 0 ? (
                <table className="w-full self-start border-collapse text-label" data-tour="fingerprints">
                  <caption className="pb-1 text-left text-meta text-ink-3">Mean RSSI (dBm) heard by each scanner; strongest in bold.</caption>
                  <thead>
                    <tr className="text-left text-meta text-ink-3">
                      <th className="py-1 pr-2 font-normal">Walked</th>
                      {scanners.map((scanner) => (
                        <th key={scanner} className="px-1.5 py-1 text-right font-normal">
                          {roomName(scanner)}
                        </th>
                      ))}
                      <th className="py-1 pl-1.5 text-right font-normal">n</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(calibration.fingerprints).map(([room, row]) => {
                      const best = Math.max(...Object.values(row));
                      return (
                        <tr key={room} className="border-t border-line-soft">
                          <td className="py-1 pr-2 text-ink">{roomName(room)}</td>
                          {scanners.map((scanner) => (
                            <td key={scanner} className={cn("readout px-1.5 py-1 text-right", row[scanner] === best ? "font-semibold text-ink" : "text-ink-2")}>
                              {row[scanner] === undefined ? "–" : row[scanner].toFixed(0)}
                            </td>
                          ))}
                          <td className="readout py-1 pl-1.5 text-right text-ink-2">{calibration.counts[room] ?? 0}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <p className="self-start rounded-panel border border-dashed border-line px-3 py-2 text-label text-ink-2">
                  The fingerprint table fills in here, one row per room you walk.
                </p>
              )}
            </div>
          </div>
        )}

        {step === 4 && (
          <div className="flex flex-col gap-4" data-tour="setup-live">
            {device ? (
              <>
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                  <span className="text-title font-semibold text-ink">{device.label}</span>
                  <StatusTag status={device.status} />
                  <span className="text-label text-ink-2">in {roomName(device.room)}</span>
                  <SourceBadge source={kindId === "microphone" ? MIC_SOURCE : device.source} size="tag" />
                  <Button size="sm" className="ml-auto" data-action="another" onClick={() => restart(kindId)}>
                    <RotateCcw className="size-4" />
                    Set up another
                  </Button>
                </div>
                {kindId === "microphone" ? (
                  <div className="flex flex-col gap-2">
                    <span className="text-meta text-ink-2">Sound level in this tab</span>
                    <span className="h-3 rounded-[2px] bg-[var(--chart-grid)]">
                      <span className="block h-full rounded-[2px] bg-sound" style={{ width: `${Math.round((mic.level ?? 0) * 100)}%` }} />
                    </span>
                    {mic.level === null && (
                      <div>
                        <Button onClick={() => void mic.start()}>
                          <Mic />
                          Allow the microphone
                        </Button>
                      </div>
                    )}
                  </div>
                ) : (
                  <>
                    <LiveReading device={device} />
                    <div className="grid grid-cols-3 gap-6 border-t border-line-soft pt-3">
                      <Readout label="Readings" value={device.readings} />
                      <Readout label="Rate" value={device.ratePerMin?.toFixed(0) ?? "–"} unit="per min" />
                      <Readout label="Last seen" value={clockOf(device.lastSeen)} />
                    </div>
                  </>
                )}
                {fit && (
                  <p className="text-label text-ink-2">
                    Fingerprints saved{typeof fit.samples === "number" ? ` from ${fit.samples} samples` : ""}.{" "}
                    {fit.fitted ? "The presence fusion now uses them instead of the path-loss model." : "The fusion keeps its path-loss model until every scanner has been heard."}
                  </p>
                )}
              </>
            ) : (
              <p className="text-body text-ink-2">No device selected yet. Go back to first contact.</p>
            )}
          </div>
        )}

        {error && <p className="mt-3 text-label text-crit">{error}</p>}
        </motion.div>
      </div>
    </div>
  );
}
