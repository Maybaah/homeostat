import type { DataSource } from "./core";

export type HardwareDeviceKind =
  | "ble-scanner"
  | "csi-node"
  | "esp32-cam"
  | "microphone"
  | "power-meter"
  | "smart-plug"
  | "thermal"
  | "motion";

export type HardwareDeviceStatus = "pending" | "online" | "offline" | "calibrating";

export type HardwareDevice = {
  id: string;
  kind: HardwareDeviceKind;
  label: string;
  room: string | null;
  status: HardwareDeviceStatus;
  firstSeen: string | null;
  lastSeen: string | null;
  readings: number;
  lastReading?: Record<string, unknown>;
  firmware?: string;
  source: DataSource;
  ip?: string;
  capabilities?: string[];
  simulated?: boolean;
  ratePerMin?: number;
  rejected?: number;
};

export type HardwareDevicesResponse = { devices: HardwareDevice[] };

export type RegisterDeviceRequest = {
  id?: string;
  kind: HardwareDeviceKind;
  label?: string;
  room?: string | null;
  firmware?: string;
  capabilities?: string[];
  ip?: string;
  simulated?: boolean;
};
export type UpdateDeviceRequest = { room?: string | null; label?: string };
export type RegisterDeviceResponse = { device: HardwareDevice };

export type BleIngest = {
  device: string;
  t?: string;
  readings: { beacon: string; rssi: number; max?: number; n?: number }[];
  windowMs?: number;
};
export type CsiIngest = {
  device: string;
  t?: string;
  amplitude: number[][];
  rssi?: number;
  mac?: string;
  rateHz?: number;
  channel?: number;
  subcarriers?: number;
  dropped?: number;
};
export type ThermalIngest = { device: string; t?: string; w: number; h: number; pixels: number[]; unit?: string };
export type MotionIngest = { device: string; t?: string; motion: boolean };
export type PowerIngest = { device: string; t?: string; watts: number; voltage?: number; kwh?: number };

export type IngestResponse = { ok: true; device: HardwareDevice };

export type CameraFrame = {
  id: string;
  t: string;
  device: string;
  contentType: string;
  width?: number;
  height?: number;
  url: string;
  trigger?: string;
  bytes?: number;
};
export type CameraLatestResponse = { frame: CameraFrame | null };

export type HardwareReadingKind = "ble" | "csi" | "thermal" | "motion" | "power";

export type HardwareReadingEvent = {
  deviceId: string;
  device: string;
  kind: HardwareReadingKind;
  deviceKind: HardwareDeviceKind;
  room: string | null;
  t: string;
  payload: Record<string, unknown>;
  reading: Record<string, unknown>;
  source: DataSource;
};

export type CalibrationRequest = { person?: string; room?: string | null; beacon?: string };
export type CalibrationState = {
  active: boolean;
  person: string | null;
  room: string | null;
  beacon?: string;
  startedAt?: string;
  samples: number;
  fingerprints: Record<string, Record<string, number>>;
  counts: Record<string, number>;
};
