export type DeviceKind = "temperature" | "humidity" | "motion" | "door" | "light" | "smoke";

export type DeviceValue = number | boolean;

export type Device = {
  id: string;
  name: string;
  room: string;
  kind: DeviceKind;
  value: DeviceValue;
  unit?: string;
  updatedAt: string;
};

export type DevicesResponse = { devices: Device[] };
