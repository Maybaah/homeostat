import type { FewShotPrototype, PrototypeStore } from "./types";

export function normalize(v: ArrayLike<number>): Float32Array {
  let n = 0;
  for (let i = 0; i < v.length; i++) n += v[i] * v[i];
  n = Math.sqrt(n) || 1;
  const out = new Float32Array(v.length);
  for (let i = 0; i < v.length; i++) out[i] = v[i] / n;
  return out;
}

export function cosine(a: ArrayLike<number>, b: ArrayLike<number>): number {
  let d = 0;
  let na = 0;
  let nb = 0;
  for (let i = 0; i < a.length; i++) {
    d += a[i] * b[i];
    na += a[i] * a[i];
    nb += b[i] * b[i];
  }
  return d / (Math.sqrt(na * nb) || 1);
}

export function meanVector(vs: ArrayLike<number>[]): Float32Array {
  const out = new Float32Array(vs[0].length);
  for (const v of vs) for (let i = 0; i < out.length; i++) out[i] += v[i] / vs.length;
  return out;
}

export function memoryStore(): PrototypeStore {
  const m = new Map<string, FewShotPrototype>();
  return {
    load: async () => [...m.values()],
    save: async (p) => void m.set(p.label, p),
    remove: async (label) => void m.delete(label),
  };
}

const DB = "homeostat-audio";
const STORE = "prototypes";

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "label" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return openDb().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const t = db.transaction(STORE, mode);
        const req = fn(t.objectStore(STORE));
        t.oncomplete = () => {
          db.close();
          resolve(req.result);
        };
        t.onerror = () => reject(t.error);
      }),
  );
}

export function indexedDbStore(): PrototypeStore {
  return {
    load: () => tx<FewShotPrototype[]>("readonly", (s) => s.getAll() as IDBRequest<FewShotPrototype[]>),
    save: (p) => tx("readwrite", (s) => s.put(p)).then(() => undefined),
    remove: (label) => tx("readwrite", (s) => s.delete(label)).then(() => undefined),
  };
}

export function defaultStore(): PrototypeStore {
  return typeof indexedDB === "undefined" ? memoryStore() : indexedDbStore();
}
