import { networkInterfaces } from "node:os";
import { fileURLToPath, URL } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import basicSsl from "@vitejs/plugin-basic-ssl";
import react from "@vitejs/plugin-react";
import { defineConfig, type Plugin } from "vite";

const engine = process.env.ENGINE_URL ?? "http://localhost:8000";
const worker = process.env.WORKER_URL ?? "http://localhost:8787";
const lan = process.env.HOMEOSTAT_LAN === "1";

function lanAddresses(): string[] {
  const out: string[] = [];
  for (const list of Object.values(networkInterfaces())) {
    for (const a of list ?? []) {
      if (a.family === "IPv4" && !a.internal && !a.address.startsWith("169.254.")) out.push(a.address);
    }
  }
  return out;
}

function announceNodeUrl(): Plugin {
  return {
    name: "homeostat-lan-url",
    configureServer(server) {
      server.httpServer?.once("listening", () => {
        const port = server.config.server.port;
        setTimeout(() => {
          for (const ip of lanAddresses()) server.config.logger.info(`  Microphone node: https://${ip}:${port}/node`);
          server.config.logger.info("  Open it on a phone on the same Wi-Fi and accept the certificate warning once.");
        }, 50);
      });
    },
  };
}

export default defineConfig({
  plugins: [react(), tailwindcss(), ...(lan ? [basicSsl({ name: "homeostat-lan" }), announceNodeUrl()] : [])],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  define: {
    "import.meta.env.VITE_LAN_HOSTS": JSON.stringify(lanAddresses().join(",")),
    "import.meta.env.VITE_LAN_MODE": JSON.stringify(lan ? "1" : ""),
  },
  server: {
    host: lan ? true : undefined,
    proxy: {
      "/engine": { target: engine, ws: true, changeOrigin: true },
      "/api": { target: worker, changeOrigin: true },
    },
  },
});
