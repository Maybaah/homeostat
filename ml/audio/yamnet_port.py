"""PyTorch port of YAMNet (MobileNetV1 on 96x64 log-mel patches) loaded from Google's yamnet.h5, exported to ONNX."""

import argparse
from pathlib import Path

import h5py
import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

CACHE = Path(__file__).resolve().parent / ".cache"
LAYERS = [(3, 2, 32, False), (3, 1, 64, True), (3, 2, 128, True), (3, 1, 128, True), (3, 2, 256, True),
          (3, 1, 256, True), (3, 2, 512, True), (3, 1, 512, True), (3, 1, 512, True), (3, 1, 512, True),
          (3, 1, 512, True), (3, 1, 512, True), (3, 2, 1024, True), (3, 1, 1024, True)]
EPS = 1e-4


def same_pad(x, stride):
    # TF "same": for even input and stride 2 the single pad cell goes bottom/right.
    if stride == 1:
        return F.pad(x, (1, 1, 1, 1))
    return F.pad(x, (0, 1, 0, 1))


class BN(nn.Module):
    def __init__(self, c):
        super().__init__()
        self.register_buffer("scale", torch.ones(c))
        self.register_buffer("shift", torch.zeros(c))

    def load(self, beta, mean, var):
        s = 1.0 / np.sqrt(var + EPS)
        self.scale.copy_(torch.from_numpy(s.astype(np.float32)))
        self.shift.copy_(torch.from_numpy((beta - mean * s).astype(np.float32)))

    def forward(self, x):
        return x * self.scale[None, :, None, None] + self.shift[None, :, None, None]


class Block(nn.Module):
    def __init__(self, cin, cout, stride, separable):
        super().__init__()
        self.stride, self.separable = stride, separable
        if separable:
            self.dw = nn.Conv2d(cin, cin, 3, stride, 0, groups=cin, bias=False)
            self.dw_bn = BN(cin)
            self.pw = nn.Conv2d(cin, cout, 1, 1, 0, bias=False)
            self.pw_bn = BN(cout)
        else:
            self.conv = nn.Conv2d(cin, cout, 3, stride, 0, bias=False)
            self.bn = BN(cout)

    def forward(self, x):
        if not self.separable:
            return F.relu(self.bn(self.conv(same_pad(x, self.stride))))
        x = F.relu(self.dw_bn(self.dw(same_pad(x, self.stride))))
        return F.relu(self.pw_bn(self.pw(x)))


class YAMNet(nn.Module):
    def __init__(self):
        super().__init__()
        blocks, cin = [], 1
        for _, stride, cout, sep in LAYERS:
            blocks.append(Block(cin, cout, stride, sep))
            cin = cout
        self.blocks = nn.ModuleList(blocks)
        self.logits = nn.Linear(1024, 521)

    def forward(self, patches):
        x = patches[:, None, :, :]
        for b in self.blocks:
            x = b(x)
        emb = x.mean(dim=(2, 3))
        return torch.sigmoid(self.logits(emb)), emb


def load_h5(model: YAMNet, path: Path):
    with h5py.File(path, "r") as f:
        ds = {}
        f.visititems(lambda n, o: ds.__setitem__(n, o[()]) if isinstance(o, h5py.Dataset) else None)

    def get(suffix):
        hits = [k for k in ds if k.endswith(suffix)]
        assert len(hits) == 1, (suffix, hits)
        return ds[hits[0]]

    def bn(mod, prefix):
        mod.load(get(f"{prefix}/beta:0"), get(f"{prefix}/moving_mean:0"), get(f"{prefix}/moving_variance:0"))

    with torch.no_grad():
        for i, b in enumerate(model.blocks, start=1):
            n = f"layer{i}"
            if b.separable:
                b.dw.weight.copy_(torch.from_numpy(get(f"{n}/depthwise_conv/depthwise_kernel:0").transpose(2, 3, 0, 1)))
                bn(b.dw_bn, f"{n}/depthwise_conv/bn")
                b.pw.weight.copy_(torch.from_numpy(get(f"{n}/pointwise_conv/kernel:0").transpose(3, 2, 0, 1)))
                bn(b.pw_bn, f"{n}/pointwise_conv/bn")
            else:
                b.conv.weight.copy_(torch.from_numpy(get(f"{n}/conv/kernel:0").transpose(3, 2, 0, 1)))
                bn(b.bn, f"{n}/conv/bn")
        dense = [k for k in ds if ds[k].shape == (1024, 521)]
        bias = [k for k in ds if ds[k].shape == (521,)]
        assert len(dense) == 1 and len(bias) == 1, (dense, bias)
        model.logits.weight.copy_(torch.from_numpy(ds[dense[0]].T))
        model.logits.bias.copy_(torch.from_numpy(ds[bias[0]]))
    return model


def build() -> YAMNet:
    return load_h5(YAMNet(), CACHE / "yamnet.h5").eval()


def export(out: Path):
    model = build()
    dummy = torch.zeros(2, 96, 64)
    out.parent.mkdir(parents=True, exist_ok=True)
    torch.onnx.export(model, (dummy,), str(out), input_names=["patches"], output_names=["scores", "embeddings"],
                      dynamic_axes={"patches": {0: "n"}, "scores": {0: "n"}, "embeddings": {0: "n"}},
                      opset_version=17, dynamo=False)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[2] / "frontend/public/models/audio/yamnet.onnx"))
    print(export(Path(ap.parse_args().out)))
