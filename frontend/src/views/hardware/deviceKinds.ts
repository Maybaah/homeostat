import type { HardwareDeviceKind } from "@hackathon418/shared";
import { Camera, Mic, Plug, Radio, Smartphone, Wifi, type LucideIcon } from "lucide-react";

export type SetupKind = "esp32-cam" | "ble-scanner" | "csi-node" | "power-meter" | "microphone" | "phone-mic";

export type Instruction = { title: string; body?: string; code?: string; qr?: string };

export type SetupContext = { origin: string; engineUrl: string; local: boolean; nodeUrl: string; lanReady: boolean };

export type KindInfo = {
  id: SetupKind;
  label: string;
  short?: string;
  what: string;
  icon: LucideIcon;
  simulator?: string;
  calibrates: boolean;
  route: string;
  instructions: (ctx: SetupContext) => Instruction[];
};

export const KIND_LABEL: Record<HardwareDeviceKind, string> = {
  "esp32-cam": "ESP32-CAM",
  "ble-scanner": "BLE scanner",
  "csi-node": "CSI node",
  "power-meter": "Power meter",
  "smart-plug": "Smart plug",
  microphone: "Microphone",
  thermal: "Thermal array",
  motion: "Motion sensor",
};

export function setupContext(): SetupContext {
  const local = ["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  const hosts = String(import.meta.env.VITE_LAN_HOSTS ?? "").split(",").filter(Boolean);
  const lanMode = import.meta.env.VITE_LAN_MODE === "1";
  const port = location.port ? `:${location.port}` : "";
  const nodeOrigin = !local && location.protocol === "https:" ? location.origin : `https://${hosts[0] ?? "<this laptop's LAN IP>"}${port}`;
  return {
    origin: location.origin,
    engineUrl: local ? "http://<this laptop's LAN IP>:8000" : `http://${location.hostname}:8000`,
    local,
    nodeUrl: `${nodeOrigin}/node?name=Phone`,
    lanReady: lanMode || (!local && location.protocol === "https:"),
  };
}

export function isNodeDevice(device: { kind: string; id: string; firmware?: string }): boolean {
  return device.kind === "microphone" && (device.firmware === "browser node" || device.id.startsWith("node-"));
}

const lanNote = (ctx: SetupContext): Instruction => ({
  title: "Let the board reach the engine",
  body: ctx.local
    ? "This page is open on localhost, which a board cannot reach. Start the engine on all interfaces, allow inbound TCP 8000 in Windows Firewall, and put this laptop's LAN address in ENGINE_URL."
    : "Start the engine on all interfaces and allow inbound TCP 8000 in Windows Firewall on the private network.",
  code: "uv run --project engine python -m homeostat --host 0.0.0.0",
});

const secrets = (ctx: SetupContext, label: string, extra: string[] = []): string =>
  [
    '#define WIFI_SSID "your-wifi"',
    '#define WIFI_PASSWORD "your-password"',
    `#define ENGINE_URL "${ctx.engineUrl}"`,
    '#define HOMEOSTAT_KEY ""',
    `#define DEVICE_LABEL "${label}"`,
    ...extra,
  ].join("\n");

const flash = (folder: string): string =>
  [`cd firmware/${folder}`, "pio run -t upload --upload-port COM5", "pio device monitor -p COM5"].join("\n");

const LED = "One short pulse of the status LED every 3 s means the last post was accepted. Two pulses: the engine was not reached (URL, key or firewall).";

export const KINDS: KindInfo[] = [
  {
    id: "esp32-cam",
    label: "ESP32-CAM",
    what: "Fridge camera",
    icon: Camera,
    simulator: "camera",
    calibrates: false,
    route: "POST /engine/hardware/camera/frame",
    instructions: (ctx) => [
      {
        title: "Wire it",
        body: "Seat the AI-Thinker ESP32-CAM (OV2640) on its CH340 MB base and connect the base by USB. It appears as COMx under Ports in Device Manager. An optional push button goes between GPIO 13 and ground.",
      },
      {
        title: "Configure",
        body: "In firmware/esp32-cam-fridge/fridge_cam copy secrets.example.h to secrets.h and set:",
        code: secrets(ctx, "Fridge camera", ["#define PUSH_INTERVAL_S 60", "#define FLASH_ON_CAPTURE 1"]),
      },
      { title: "Flash", body: "PlatformIO Core 6 (uv tool install platformio). The monitor runs at 115200.", code: flash("esp32-cam-fridge") },
      lanNote(ctx),
      {
        title: "Place it",
        body: `Point it into the fridge. It posts a photo on boot, every 60 s, when the door opens (brightness jump) and on the button. ${LED}`,
      },
    ],
  },
  {
    id: "ble-scanner",
    label: "BLE scanner",
    what: "Who is near, by phone or watch",
    icon: Radio,
    simulator: "ble",
    calibrates: true,
    route: "POST /engine/hardware/ingest/ble",
    instructions: (ctx) => [
      { title: "Wire it", body: "Any ESP32 dev board on USB is enough. One scanner per room gives the fusion a receiver there." },
      {
        title: "Configure",
        body: "In firmware/esp32-ble-scanner/ble_scanner copy secrets.example.h to secrets.h. Name each beacon with the person id plus what they carry:",
        code: secrets(ctx, "BLE scanner", [
          "static const KnownBeacon KNOWN_BEACONS[] = {",
          '    {"ibeacon:e2c56db5-dffb-48d2-b060-d0f5a71096e0:1:1", "ava-phone"},',
          '    {"aa:bb:cc:dd:ee:01", "ava-watch"},',
          "};",
        ]),
      },
      { title: "Flash", body: "Needs NimBLE-Arduino 1.4.3 (PlatformIO fetches it). The monitor runs at 115200.", code: flash("esp32-ble-scanner") },
      lanNote(ctx),
      { title: "Place it", body: `Mount it at chest height in the room it will stand for. It posts the mean RSSI of each known beacon once a second. ${LED}` },
    ],
  },
  {
    id: "csi-node",
    label: "CSI node",
    what: "Movement and breathing from Wi-Fi",
    icon: Wifi,
    simulator: "csi",
    calibrates: false,
    route: "POST /engine/hardware/ingest/csi",
    instructions: (ctx) => [
      { title: "Wire it", body: "Any ESP32 dev board on USB. No extra parts: it measures the Wi-Fi channel between itself and the router." },
      {
        title: "Configure",
        body: "In firmware/esp32-csi-node/csi_node copy secrets.example.h to secrets.h and set:",
        code: secrets(ctx, "CSI node", ["#define CSI_RATE_HZ 50", "#define CSI_SUBCARRIERS 64"]),
      },
      { title: "Flash", body: "The monitor runs at 921600.", code: flash("esp32-csi-node") },
      lanNote(ctx),
      {
        title: "Place it",
        body: `Put it across the room from the router so people walk through the link. It pings the router 50 times a second and posts one-second batches of 64 subcarrier amplitudes. ${LED}`,
      },
    ],
  },
  {
    id: "power-meter",
    label: "Power meter",
    what: "Mains total or a smart plug",
    icon: Plug,
    simulator: "power",
    calibrates: false,
    route: "POST /engine/hardware/ingest/power",
    instructions: (ctx) => [
      {
        title: "Pick a source",
        body: "There is no firmware for this one. Any clamp meter, Shelly or Tasmota plug works through a small bridge that posts watts to the engine about once a second.",
      },
      {
        title: "Post readings",
        body: "The device registers itself with its first reading. The same disaggregator that reads the twin's mains then reads yours.",
        code: `curl -X POST ${ctx.origin}/engine/hardware/ingest/power -H "content-type: application/json" -d "{\\"device\\": \\"meter-1\\", \\"watts\\": 412.5, \\"voltage\\": 239.8}"`,
      },
    ],
  },
  {
    id: "microphone",
    label: "This laptop's microphone",
    short: "Laptop microphone",
    what: "Household sounds, in this tab",
    icon: Mic,
    calibrates: false,
    route: "POST /engine/audio/event",
    instructions: () => [
      {
        title: "Nothing to flash",
        body: "The microphone is read in this browser tab. Sound is classified here and only the label and its confidence go to the engine. No speech recognition, and the audio never leaves the tab.",
      },
      { title: "Next", body: "Allow the microphone in the next step, then say which room this laptop is in. The Hears view shows the live spectrogram and the events." },
    ],
  },
  {
    id: "phone-mic",
    label: "Phone as microphone",
    short: "Phone as mic",
    what: "A second microphone in another room",
    icon: Smartphone,
    calibrates: false,
    route: "POST /engine/hardware/register",
    instructions: (ctx) => [
      {
        title: "Open the node page on the phone",
        body: ctx.lanReady
          ? "Same Wi-Fi as this laptop. Scan the code or type the address, then accept the certificate warning once (the certificate is self-signed)."
          : "Phones only get the microphone over https. Start the LAN mode on this laptop first, then scan the code on the phone and accept the certificate warning once.",
        code: ctx.lanReady ? ctx.nodeUrl : `npm run dev:lan\n${ctx.nodeUrl}`,
        qr: ctx.nodeUrl,
      },
      {
        title: "Allow the microphone",
        body: "Pick the room on the phone and tap Start listening; the browser asks once. On iPhone the tap is required and the screen must stay on. Audio never leaves the phone: only a label, a confidence and a loudness figure are sent.",
      },
      { title: "Node appears live", body: "The next step completes by itself when the phone registers as a microphone." },
      { title: "Assign the room", body: "Confirm the room here. When two phones hear the same sound, the home keeps one event in the louder room and lists both." },
    ],
  },
];

export function simulatorCommand(ctx: SetupContext, alias?: string, assign = false): string {
  return `uv run --project tools/sim-devices sim-devices${alias ? ` ${alias}` : ""} --engine ${ctx.origin}${assign ? " --assign" : ""}`;
}
