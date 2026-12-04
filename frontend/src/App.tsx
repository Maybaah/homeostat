import { useState } from "react";
import ChatPage from "./pages/ChatPage";
import DevicesPage from "./pages/DevicesPage";
import JsonPage from "./pages/JsonPage";

const TABS = {
  devices: { label: "Devices", Page: DevicesPage },
  chat: { label: "Chat", Page: ChatPage },
  json: { label: "Structured JSON", Page: JsonPage },
};

type Tab = keyof typeof TABS;

export default function App() {
  const [tab, setTab] = useState<Tab>("devices");
  const { Page } = TABS[tab];
  return (
    <main>
      <header>
        <h1>hackathon418</h1>
        <nav>
          {(Object.keys(TABS) as Tab[]).map((key) => (
            <button key={key} className={tab === key ? "" : "ghost"} onClick={() => setTab(key)}>
              {TABS[key].label}
            </button>
          ))}
        </nav>
      </header>
      <Page />
    </main>
  );
}
