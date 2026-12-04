import type { Attachment } from "@hackathon418/shared";

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/gif", "image/webp"];

function toBase64(buf: ArrayBuffer) {
  let bin = "";
  const bytes = new Uint8Array(buf);
  for (let i = 0; i < bytes.length; i += 0x8000) {
    bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(bin);
}

async function sheetToText(buf: ArrayBuffer) {
  const XLSX = await import("xlsx");
  const wb = XLSX.read(buf, { type: "array" });
  return wb.SheetNames.map((name) => `## Sheet: ${name}\n${XLSX.utils.sheet_to_csv(wb.Sheets[name])}`).join("\n\n");
}

export async function readAttachment(file: File): Promise<Attachment> {
  const name = file.name;
  const ext = name.split(".").pop()?.toLowerCase() ?? "";
  if (IMAGE_TYPES.includes(file.type)) {
    return { kind: "image", name, mediaType: file.type, data: toBase64(await file.arrayBuffer()) };
  }
  if (file.type === "application/pdf" || ext === "pdf") {
    return { kind: "pdf", name, data: toBase64(await file.arrayBuffer()) };
  }
  if (["xlsx", "xls", "ods"].includes(ext)) {
    return { kind: "text", name, text: await sheetToText(await file.arrayBuffer()) };
  }
  return { kind: "text", name, text: await file.text() };
}
