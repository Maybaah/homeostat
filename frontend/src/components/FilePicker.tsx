import { useRef } from "react";
import type { Attachment } from "@hackathon418/shared";
import { readAttachment } from "../lib/files";

export function FilePicker({ files, setFiles }: { files: Attachment[]; setFiles: (f: Attachment[]) => void }) {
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
