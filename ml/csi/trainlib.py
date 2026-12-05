import json
import time

import numpy as np
import torch
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score
from torch import nn


def pick_device() -> torch.device:
    if torch.cuda.is_available():
        try:
            torch.zeros(1, device="cuda")
            return torch.device("cuda")
        except RuntimeError:
            pass
    return torch.device("cpu")


def seed_all(seed: int) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)


def augment(x: torch.Tensor) -> torch.Tensor:
    b, _, t = x.shape
    shift = int(np.random.randint(0, t))
    x = torch.roll(x, shifts=shift, dims=2) if np.random.rand() < 0.5 else x
    scale = 1 + 0.1 * torch.randn(b, 1, 1, device=x.device)
    noise = 0.02 * x.std() * torch.randn_like(x)
    return x * scale + noise


def predict(model: nn.Module, x: np.ndarray, device: torch.device, bs: int = 32) -> np.ndarray:
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(x), bs):
            xb = torch.from_numpy(x[i:i + bs].astype(np.float32)).to(device)
            out.append(torch.softmax(model(xb), dim=1).cpu().numpy())
    return np.concatenate(out)


def fit_classifier(model, xtr, ytr, xva, yva, device, epochs=40, bs=16, lr=2e-3, log=print):
    model.to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-3)
    sched = torch.optim.lr_scheduler.OneCycleLR(opt, max_lr=lr, total_steps=epochs * ((len(xtr) + bs - 1) // bs))
    lossf = nn.CrossEntropyLoss(label_smoothing=0.05)
    best, best_state = -1.0, None
    t0 = time.time()
    for ep in range(epochs):
        model.train()
        perm = np.random.permutation(len(xtr))
        tot = 0.0
        for i in range(0, len(perm), bs):
            idx = perm[i:i + bs]
            xb = torch.from_numpy(xtr[idx].astype(np.float32)).to(device)
            yb = torch.from_numpy(ytr[idx]).long().to(device)
            loss = lossf(model(augment(xb)), yb)
            opt.zero_grad()
            loss.backward()
            opt.step()
            sched.step()
            tot += loss.item() * len(idx)
        pv = predict(model, xva, device).argmax(1)
        f1 = f1_score(yva, pv, average="macro")
        if f1 >= best:
            best = f1
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
        log(f"epoch {ep + 1}/{epochs} loss {tot / len(xtr):.4f} val_acc {accuracy_score(yva, pv):.4f} val_f1 {f1:.4f} ({time.time() - t0:.0f}s)")
    model.load_state_dict(best_state)
    return model, best


def metrics(y: np.ndarray, p: np.ndarray, classes: list[str]) -> dict:
    yp = p.argmax(1)
    return {
        "accuracy": round(float(accuracy_score(y, yp)), 4),
        "macroF1": round(float(f1_score(y, yp, average="macro")), 4),
        "n": int(len(y)),
        "confusion": {"labels": classes, "matrix": confusion_matrix(y, yp, labels=list(range(len(classes)))).tolist()},
    }


def export_onnx(model: nn.Module, example: torch.Tensor, path, input_name="csi", output_name="logits") -> None:
    model = model.cpu().eval()
    torch.onnx.export(
        model,
        example,
        str(path),
        input_names=[input_name],
        output_names=[output_name],
        dynamic_axes={input_name: {0: "batch"}, output_name: {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )


def verify_onnx(path, x: np.ndarray, torch_probs: np.ndarray) -> float:
    import onnxruntime as ort

    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    logits = sess.run(None, {sess.get_inputs()[0].name: x.astype(np.float32)})[0]
    e = np.exp(logits - logits.max(1, keepdims=True))
    probs = e / e.sum(1, keepdims=True)
    return float(np.abs(probs - torch_probs).max())


def dump(path, obj) -> None:
    path.write_text(json.dumps(obj, indent=2), encoding="utf-8")
