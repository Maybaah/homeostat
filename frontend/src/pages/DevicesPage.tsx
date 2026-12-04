import { useEffect, useState } from "react";
import type { Device } from "@hackathon418/shared";
import { getDevices } from "../api/client";

function format(device: Device) {
  if (typeof device.value === "number") return `${device.value}${device.unit ?? ""}`;
  const labels: Record<string, [string, string]> = {
    motion: ["Motion", "Still"],
    door: ["Open", "Closed"],
    light: ["On", "Off"],
    smoke: ["Smoke!", "Clear"],
  };
  const [on, off] = labels[device.kind] ?? ["On", "Off"];
  return device.value ? on : off;
}

export default function DevicesPage() {
  const [devices, setDevices] = useState<Device[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    const load = () =>
      getDevices()
        .then((r) => {
          setDevices(r.devices);
          setError("");
        })
        .catch((e) => setError(e instanceof Error ? e.message : String(e)));
    load();
    const timer = setInterval(load, 5000);
    return () => clearInterval(timer);
  }, []);

  return (
    <section className="panel">
      {error && <p className="error">{error}</p>}
      <div className="grid">
        {devices.map((d) => (
          <div key={d.id} className="card">
            <small>{d.room}</small>
            <strong>{d.name}</strong>
            <span className="value">{format(d)}</span>
          </div>
        ))}
      </div>
    </section>
  );
}
