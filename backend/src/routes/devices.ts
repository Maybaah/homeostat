import type { DevicesResponse } from "@homeostat/shared";
import { simulateDevices } from "../devices/simulator";
import { json } from "../http";

export function devices() {
  const body: DevicesResponse = { devices: simulateDevices(new Date()) };
  return json(body);
}
