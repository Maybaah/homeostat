import { createBrowserRouter } from "react-router";
import { KitPage } from "@/kit/KitPage";
import { HardwareView, HearsView, HomeView, MetabolismView, PeopleView, ProcessesView, SensesView } from "@/views";
import { AppShell } from "./AppShell";

export const router = createBrowserRouter([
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
      { path: "/kit", element: <KitPage /> },
      { path: "*", element: <HomeView /> },
    ],
  },
]);
