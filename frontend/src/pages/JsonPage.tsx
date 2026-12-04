import { useState } from "react";
import type { Attachment } from "@hackathon418/shared";
import { askJson } from "../api/client";
import { FilePicker } from "../components/FilePicker";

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

export default function JsonPage() {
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
