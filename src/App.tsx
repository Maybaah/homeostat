import { useRef, useState } from "react";
import { askJson, streamChat, type Attachment, type ChatTurn } from "./api";
import { readAttachment } from "./files";

const EXAMPLE_SCHEMA = `{
  "type": "object",
  "properties": {
    "summary": { "type": "string" },
    "issues": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "severity": { "type": "string", "enum": ["low", "medium", "high"] },
          "description": { "type": "string" }
        },
        "required": ["severity", "description"],
        "additionalProperties": false
      }
    }
  },
  "required": ["summary", "issues"],
  "additionalProperties": false
}`;

function FilePicker({ files, setFiles }: { files: Attachment[]; setFiles: (f: Attachment[]) => void }) {
  const input = useRef<HTMLInputElement>(null);
  return (
    <div className="files">
      <button type="button" className="ghost" onClick={() => input.current?.click()}>
        Attach
      </button>
      <input
        ref={input}
        type="file"
        multiple
        hidden
        onChange={async (e) => {
          const picked = await Promise.all([...(e.target.files ?? [])].map(readAttachment));
          setFiles([...files, ...picked]);
          e.target.value = "";
        }}
      />
      {files.map((f, i) => (
        <span key={i} className="chip" onClick={() => setFiles(files.filter((_, j) => j !== i))}>
          {f.name} ×
        </span>
      ))}
    </div>
  );
}

function Chat() {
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

function Extract() {
  const [prompt, setPrompt] = useState("Review the attached text and list the issues you find.");
  const [schema, setSchema] = useState(EXAMPLE_SCHEMA);
  const [files, setFiles] = useState<Attachment[]>([]);
  const [result, setResult] = useState("");
  const [busy, setBusy] = useState(false);

  async function run() {
    setBusy(true);
    setResult("");
    try {
      const data = await askJson({ prompt, schema: JSON.parse(schema), files });
      setResult(JSON.stringify(data, null, 2));
    } catch (e) {
      setResult(`Error: ${e instanceof Error ? e.message : String(e)}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="panel">
      <label>Prompt</label>
      <textarea value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      <label>JSON Schema of the answer</label>
      <textarea className="code" rows={12} value={schema} onChange={(e) => setSchema(e.target.value)} />
      <FilePicker files={files} setFiles={setFiles} />
      <button onClick={run} disabled={busy}>
        {busy ? "Thinking…" : "Run"}
      </button>
      {result && <pre className="code">{result}</pre>}
    </section>
  );
}

export default function App() {
  const [tab, setTab] = useState<"chat" | "json">("chat");
  return (
    <main>
      <header>
        <h1>hackathon418</h1>
        <nav>
          <button className={tab === "chat" ? "" : "ghost"} onClick={() => setTab("chat")}>
            Chat
          </button>
          <button className={tab === "json" ? "" : "ghost"} onClick={() => setTab("json")}>
            Structured JSON
          </button>
        </nav>
      </header>
      {tab === "chat" ? <Chat /> : <Extract />}
    </main>
  );
}
