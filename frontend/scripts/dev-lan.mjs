import { spawn } from "node:child_process";

const child = spawn(["vite", "--host", ...process.argv.slice(2)].join(" "), {
  stdio: "inherit",
  shell: true,
  env: { ...process.env, HOMEOSTAT_LAN: "1" },
});
child.on("exit", (code) => process.exit(code ?? 0));
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => child.kill(signal));
