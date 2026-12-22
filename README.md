# Robotics Control Application

[![CI](https://github.com/SepehrMortazavi/robotics_app/actions/workflows/ci.yml/badge.svg)](https://github.com/SepehrMortazavi/robotics_app/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A Django application for working with SO-101 robot arms: connect a leader and a follower arm, start teleoperation, record datasets and train a policy by behaviour cloning. The interface, the recording and the training also run without a robot.

![Dashboard](docs/screenshots/dashboard.png)

| Training | Datasets |
| :-: | :-: |
| ![Training runs with measured error](docs/screenshots/training.png) | ![Dataset management](docs/screenshots/datasets.png) |

## What works, and with what

| Function | Real hardware | Without hardware |
| :-- | :-- | :-- |
| Connect SO-100 and SO-101 arms | Yes, through [LeRobot](https://github.com/huggingface/lerobot) | Page only |
| Teleoperation with a leader arm | Yes, through LeRobot | No |
| Cameras | OpenCV and Intel RealSense | No |
| Dataset recording | With the LeRobot scripts in `Lerobot/` | Web interface, simulated movement |
| Training | On recorded joint positions | On simulated recordings |
| Model test | Dry run, nothing is sent to the arm | Dry run |
| Manipulation page | Prototype of the interface, commands are simulated | Same |
| Simulation | MuJoCo through `gym_hil`, configuration for Isaac Sim | Needs the additional packages |

Simulated recordings are marked in the data and in the training result.

## Training

The model is a small neural network in PyTorch. It learns to predict the next commanded joint positions from the current ones.

* The last 20 percent of every episode are kept for validation.
* The reported number is the mean error on these unseen frames.
* It is compared with a baseline that keeps the current position. Only a lower error than the baseline means that the model learned something.

The code is in [`control/training.py`](control/training.py). Policies that use camera images, such as ACT, are trained with LeRobot and not with this application.

## Start

Python 3.12 or newer is required.

```bash
git clone https://github.com/SepehrMortazavi/robotics_app.git
cd robotics_app
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open <http://127.0.0.1:8000>. Record a dataset under *Datasets*, then train it under *AI Training*.

For real arms and RealSense cameras:

```bash
pip install -r requirements-hardware.txt
python scripts/check_lerobot.py
```

## Structure

```mermaid
flowchart LR
    B[Browser] --> V[Django views]
    V --> M[(SQLite<br>robots, datasets, runs)]
    V --> L[LeRobot bridge] --> R[SO-101 arms]
    V --> D[Recorder] --> F[(JSONL files)]
    F --> T[Behaviour cloning<br>PyTorch] --> P[Dry run]
    V --> S[Simulation<br>MuJoCo, Isaac Sim]
```

| Path | Content |
| :-- | :-- |
| `control/lerobot_bridge.py` | Connection, teleoperation and cameras with LeRobot |
| `control/training.py` | Training, validation and prediction |
| `control/robot_utils.py` | Device search, calibration data, recording |
| `control/simulation_utils.py`, `control/isaac_sim_utils.py` | Simulation environments |
| `control/tests` | Automated tests, no hardware needed |
| `Lerobot` | Scripts for recording, replay and teleoperation |
| `scripts` | Installation and hardware checks |

## Tests

```bash
python manage.py test
```

The tests open every page, train a model on a known movement and check that it beats the baseline.

## Configuration

| Variable | Meaning |
| :-- | :-- |
| `DJANGO_DEBUG` | `true` by default. Set to `false` outside of development |
| `DJANGO_SECRET_KEY` | Required when debug mode is off |
| `DJANGO_ALLOWED_HOSTS` | Host names, separated by commas |

The application has no user accounts. Run it only in a trusted network, because everyone who can open it can control the connected arms.

## Safety

Teleoperation moves real motors. Keep the working area free and the power switch within reach.

## License

[MIT License](LICENSE). The bundled icons are from [Font Awesome Free](control/static/control/vendor/fontawesome/LICENSE.txt).
