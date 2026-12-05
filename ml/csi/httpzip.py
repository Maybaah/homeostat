import bisect
import io
import time
import zipfile

import requests


class QuotaError(IOError):
    pass


class HttpRangeFile(io.RawIOBase):
    def __init__(self, url: str, size: int | None = None, min_fetch: int = 1 << 16):
        self.url = url
        self.session = requests.Session()
        if size is None:
            r = self.session.get(url, headers={"Range": "bytes=0-0"}, timeout=60, stream=True)
            r.close()
            size = int(r.headers["Content-Range"].split("/")[-1])
        self.size = size
        self.pos = 0
        self.min_fetch = min_fetch
        self.starts: list[int] = []
        self.blobs: list[bytes] = []
        self.fetched = 0
        self.requests = 0

    def readable(self):
        return True

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        if whence == 0:
            self.pos = offset
        elif whence == 1:
            self.pos += offset
        else:
            self.pos = self.size + offset
        return self.pos

    def _range(self, start: int, end: int, chunks: list[bytes]) -> None:
        got = start
        quota = 0
        for attempt in range(12):
            try:
                with self.session.get(self.url, headers={"Range": f"bytes={got}-{end}"}, timeout=120, stream=True) as r:
                    self.requests += 1
                    if r.status_code != 206:
                        quota += 1
                        time.sleep(min(30, 2 * (attempt + 1)))
                        continue
                    for c in r.iter_content(1 << 20):
                        chunks.append(c)
                        got += len(c)
                if got > end:
                    return
            except requests.RequestException:
                time.sleep(3 * (attempt + 1))
        raise QuotaError(f"range {start}-{end} failed after retries ({quota} quota responses)")

    def fetch(self, start: int, end: int, step: int = 16 << 20) -> None:
        end = min(end, self.size - 1)
        chunks: list[bytes] = []
        for s in range(start, end + 1, step):
            self._range(s, min(s + step - 1, end), chunks)
        data = b"".join(chunks)
        self.fetched += len(data)
        i = bisect.bisect_left(self.starts, start)
        self.starts.insert(i, start)
        self.blobs.insert(i, data)

    def _lookup(self, start: int, n: int) -> bytes | None:
        i = bisect.bisect_right(self.starts, start) - 1
        while i >= 0:
            s, b = self.starts[i], self.blobs[i]
            if s <= start and start + n <= s + len(b):
                return b[start - s:start - s + n]
            i -= 1
            if i >= 0 and self.starts[i] + len(self.blobs[i]) < start:
                break
        return None

    def read(self, n=-1):
        if n is None or n < 0:
            n = self.size - self.pos
        n = min(n, self.size - self.pos)
        if n <= 0:
            return b""
        data = self._lookup(self.pos, n)
        if data is None:
            self.fetch(self.pos, self.pos + max(n, self.min_fetch) - 1)
            data = self._lookup(self.pos, n)
        self.pos += n
        return data

    def readinto(self, b):
        data = self.read(len(b))
        b[: len(data)] = data
        return len(data)


def open_remote_zip(url: str, size: int | None = None) -> tuple[zipfile.ZipFile, HttpRangeFile]:
    f = HttpRangeFile(url, size)
    f.fetch(max(0, f.size - (1 << 16)), f.size - 1)
    tail = f._lookup(max(0, f.size - (1 << 16)), min(f.size, 1 << 16))
    loc = tail.rfind(b"PK\x06\x07")
    if loc >= 0:
        z64 = int.from_bytes(tail[loc + 8:loc + 16], "little")
        f.fetch(z64, z64 + 55)
        rec = f._lookup(z64, 56)
        cd_size = int.from_bytes(rec[40:48], "little")
        cd_off = int.from_bytes(rec[48:56], "little")
    else:
        e = tail.rfind(b"PK\x05\x06")
        cd_size = int.from_bytes(tail[e + 12:e + 16], "little")
        cd_off = int.from_bytes(tail[e + 16:e + 20], "little")
    f.fetch(cd_off, cd_off + cd_size - 1)
    return zipfile.ZipFile(f), f
