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
};

export type HardwareDevicesResponse = { devices: HardwareDevice[] };

export type RegisterDeviceRequest = { id?: string; kind: HardwareDeviceKind; label?: string; room?: string | null };
export type RegisterDeviceResponse = { device: HardwareDevice };

export type BleIngest = { device: string; t?: string; readings: { beacon: string; rssi: number }[] };
export type CsiIngest = { device: string; t?: string; amplitude: number[][]; rssi?: number; mac?: string };
export type ThermalIngest = { device: string; t?: string; w: number; h: number; pixels: number[] };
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
};
export type CameraLatestResponse = { frame: CameraFrame | null };
