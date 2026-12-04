import { useState } from "react";
import type { Attachment, ChatTurn } from "@hackathon418/shared";
import { streamChat } from "../api/client";
import { FilePicker } from "../components/FilePicker";

export default function ChatPage() {
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [files, setFiles] = useState<Attachment[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function send() {
    if (!input.trim() || busy) return;
    const history: ChatTurn[] = [...turns, { role: "user", content: input }];
    setTurns([...history, { role: "assistant", content: "" }]);
    setInput("");
    setBusy(true);
    setError("");
    try {
      await streamChat({ messages: history, files }, (delta) =>
        setTurns((t) => [...t.slice(0, -1), { role: "assistant", content: t[t.length - 1].content + delta }]),
      );
      setFiles([]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <div className="log">
        {turns.map((t, i) => (
          <div key={i} className={`msg ${t.role}`}>
            {t.content || (busy ? "…" : "")}
          </div>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      <FilePicker files={files} setFiles={setFiles} />
      <div className="row">
        <textarea
          value={input}
          placeholder="Ask anything. Enter to send, Shift+Enter for a new line."
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              send();
            }
          }}
        />
        <button onClick={send} disabled={busy}>
          Send
        </button>
      </div>
    </section>
  );
}
