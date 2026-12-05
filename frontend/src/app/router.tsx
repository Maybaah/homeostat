import { createBrowserRouter } from "react-router";
import { HardwareView, HearsView, HomeView, MetabolismView, PeopleView, ProcessesView, SensesView } from "@/views";
import { AppShell } from "./AppShell";
import { NotFound } from "./ErrorBoundary";

export const router = createBrowserRouter([
  { path: "/node", lazy: async () => ({ Component: (await import("@/views/node/NodeView")).NodeView }) },
  {
    element: <AppShell />,
    children: [
      { path: "/", element: <HomeView /> },
      { path: "/senses", element: <SensesView /> },
      { path: "/people", element: <PeopleView /> },
      { path: "/metabolism", element: <MetabolismView /> },
      { path: "/hears", element: <HearsView /> },
      { path: "/hardware", element: <HardwareView /> },
      { path: "/processes", element: <ProcessesView /> },
      { path: "/kit", lazy: async () => ({ Component: (await import("@/kit/KitPage")).KitPage }) },
      { path: "*", element: <NotFound /> },
    ],
  },
]);
