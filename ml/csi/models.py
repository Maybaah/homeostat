import torch
from torch import nn


class SampleNorm(nn.Module):
    def __init__(self, mode: str = "std"):
        super().__init__()
        self.mode = mode

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        mu = x.mean(dim=2, keepdim=True)
        if self.mode == "relative":
            return (x - mu) / (mu.mean(dim=1, keepdim=True) + 1e-3) * 10.0
        x = x - mu
        s = x.pow(2).mean(dim=(1, 2), keepdim=True).sqrt()
        return x / (s + 1e-3)


class CsiCnnGru(nn.Module):
    def __init__(self, in_ch: int, n_out: int, width: int = 96, hidden: int = 64, norm: str = "std"):
        super().__init__()
        self.norm = SampleNorm(norm)
        self.conv = nn.Sequential(
            nn.Conv1d(in_ch, width, 7, stride=2, padding=3),
            nn.BatchNorm1d(width),
            nn.ReLU(),
            nn.Conv1d(width, width, 5, stride=2, padding=2),
            nn.BatchNorm1d(width),
            nn.ReLU(),
            nn.Dropout(0.2),
            nn.Conv1d(width, width, 5, stride=2, padding=2),
            nn.BatchNorm1d(width),
            nn.ReLU(),
        )
        self.gru = nn.GRU(width, hidden, batch_first=True)
        self.head = nn.Sequential(nn.Dropout(0.3), nn.Linear(hidden + width, n_out))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.conv(self.norm(x))
        out, last = self.gru(h.transpose(1, 2))
        feat = torch.cat([last[0], h.mean(dim=2)], dim=1)
        return self.head(feat)


class PoseRegressor(nn.Module):
    def __init__(self, in_ch: int, n_joints: int = 17, width: int = 128):
        super().__init__()
        self.n_joints = n_joints
        self.net = nn.Sequential(
            nn.Conv1d(in_ch, width, 3, padding=1),
            nn.BatchNorm1d(width),
            nn.ReLU(),
            nn.Conv1d(width, width, 3, padding=1),
            nn.BatchNorm1d(width),
            nn.ReLU(),
        )
        self.head = nn.Sequential(nn.Linear(width * 2, 256), nn.ReLU(), nn.Dropout(0.2), nn.Linear(256, n_joints * 3))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        h = self.net(x)
        feat = torch.cat([h.mean(dim=2), h.amax(dim=2)], dim=1)
        return self.head(feat).view(-1, self.n_joints, 3)
