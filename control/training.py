"""Behaviour cloning on recorded joint positions.

A small neural network learns to predict the next commanded joint positions from the current ones.
The last part of every episode is kept for validation. The result is compared with a simple
baseline that keeps the current position, so the numbers show whether the network learned anything.
"""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path

import torch
from torch import nn

JOINTS = 6
VALIDATION_SHARE = 0.2
MIN_PAIRS = 20


class TrainingError(Exception):
    """The dataset cannot be used for training."""


@dataclass(frozen=True)
class TrainingResult:
    model_path: str
    training_pairs: int
    validation_pairs: int
    validation_error: float
    baseline_error: float
    simulated_data: bool


class Policy(nn.Module):
    """Predicts the change of the joint positions. Scaling is part of the model."""

    def __init__(self, hidden: int = 64) -> None:
        super().__init__()
        self.register_buffer('mean', torch.zeros(JOINTS))
        self.register_buffer('scale', torch.ones(JOINTS))
        self.register_buffer('step_scale', torch.ones(JOINTS))
        self.layers = nn.Sequential(
            nn.Linear(JOINTS, hidden), nn.Tanh(),
            nn.Linear(hidden, hidden), nn.Tanh(),
            nn.Linear(hidden, JOINTS),
        )

    def forward(self, joints: torch.Tensor) -> torch.Tensor:
        return joints + self.layers((joints - self.mean) / self.scale) * self.step_scale


def _load_episodes(path: Path) -> tuple[list[tuple[torch.Tensor, torch.Tensor]], bool]:
    """Read the observations and actions of every episode, in the order of recording."""
    episodes: dict[int, list[tuple[list[float], list[float]]]] = defaultdict(list)
    simulated = False
    with path.open(encoding='utf-8') as file:
        for number, line in enumerate(file, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
                observation = [float(v) for v in record['observation']['joint_positions']]
                action = [float(v) for v in record['action']]
            except (json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
                raise TrainingError(f'line {number} is not a valid recording: {error!r}') from error
            if len(observation) != JOINTS or len(action) != JOINTS:
                raise TrainingError(f'line {number} does not have {JOINTS} joints')
            episodes[int(record.get('episode_index', 0))].append((observation, action))
            simulated = simulated or bool(record.get('info', {}).get('simulated', False))
    pairs = []
    for frames in episodes.values():
        if len(frames) > 1:
            observations = torch.tensor([observation for observation, _ in frames[:-1]])
            next_actions = torch.tensor([action for _, action in frames[1:]])
            pairs.append((observations, next_actions))
    return pairs, simulated


def train(
    dataset_path: str, output_dir: str, learning_rate: float = 1e-3, epochs: int = 400, seed: int = 0
) -> TrainingResult:
    """Train a policy, measure it on unseen frames and save it."""
    source = Path(dataset_path)
    if not source.is_file():
        raise TrainingError(f'dataset not found: {source.name}')
    episodes, simulated = _load_episodes(source)
    if sum(len(x) for x, _ in episodes) < MIN_PAIRS:
        raise TrainingError(f'at least {MIN_PAIRS + 1} frames in one episode are needed')

    train_x, train_y, val_x, val_y = [], [], [], []
    for x, y in episodes:
        cut = max(1, int(len(x) * (1 - VALIDATION_SHARE)))
        train_x.append(x[:cut])
        train_y.append(y[:cut])
        val_x.append(x[cut:])
        val_y.append(y[cut:])
    x, y = torch.cat(train_x), torch.cat(train_y)
    unseen_x, unseen_y = torch.cat(val_x), torch.cat(val_y)

    torch.manual_seed(seed)
    policy = Policy()
    policy.mean.copy_(x.mean(dim=0))
    policy.scale.copy_(x.std(dim=0).clamp_min(1e-6))
    policy.step_scale.copy_((y - x).std(dim=0).clamp_min(1e-6))
    optimizer = torch.optim.Adam(policy.parameters(), lr=learning_rate)
    target = (y - x) / policy.step_scale
    for _ in range(epochs):
        optimizer.zero_grad()
        loss = nn.functional.mse_loss((policy(x) - x) / policy.step_scale, target)
        loss.backward()
        optimizer.step()

    policy.eval()
    with torch.no_grad():
        validation_error = (policy(unseen_x) - unseen_y).abs().mean().item()
        baseline_error = (unseen_x - unseen_y).abs().mean().item()

    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    model_path = output / f'{source.stem}.pt'
    result = TrainingResult(
        model_path=str(model_path),
        training_pairs=len(x),
        validation_pairs=len(unseen_x),
        validation_error=validation_error,
        baseline_error=baseline_error,
        simulated_data=simulated,
    )
    torch.save({'state': policy.state_dict(), 'result': asdict(result)}, model_path)
    return result


def predict(model_path: str, joint_positions: list[float]) -> list[float]:
    """Load a policy and calculate the next joint positions. Nothing is sent to a robot."""
    # weights_only prevents that a manipulated file can execute code while it is loaded.
    saved = torch.load(model_path, weights_only=True)
    policy = Policy()
    policy.load_state_dict(saved['state'])
    policy.eval()
    with torch.no_grad():
        prediction: list[float] = policy(torch.tensor([joint_positions]))[0].tolist()
    return prediction
