import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { RouterProvider } from "react-router";
import { startNotifications } from "./app/notices";
import { router } from "./app/router";
import { startEngine } from "./data";
import "./styles/index.css";

void startEngine();
startNotifications();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <RouterProvider router={router} />
  </StrictMode>,
);
