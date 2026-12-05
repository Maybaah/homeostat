import re
import zipfile

import numpy as np

from common import NTU_CLASSES, RAW, WORK, load_mat_bytes

ZIP = RAW / "ntu-fi" / "NTU-Fi_HAR.zip"
POOL = 4


def main() -> None:
    xs, ys, splits, ids = [], [], [], []
    with zipfile.ZipFile(ZIP) as z:
        names = sorted(n for n in z.namelist() if n.endswith(".mat"))
        for i, n in enumerate(names):
            _, split_dir, cls, fname = n.split("/")
            m = load_mat_bytes(z.read(n))
            a = m["CSIamp"].astype(np.float32)
            assert a.shape == (342, 2000), a.shape
            a = a.reshape(342, 2000 // POOL, POOL).mean(-1)
            xs.append(a.astype(np.float16))
            ys.append(NTU_CLASSES.index(cls))
            splits.append("test" if split_dir.startswith("test") else "train")
            ids.append(f"{cls}{int(re.findall(r'\d+', fname)[0])}")
            if i % 100 == 0:
                print(i, len(names), flush=True)
    np.savez(WORK / "ntufi_har.npz", x=np.stack(xs), y=np.array(ys), split=np.array(splits), ids=np.array(ids))
    print("saved", len(xs))


if __name__ == "__main__":
    main()
