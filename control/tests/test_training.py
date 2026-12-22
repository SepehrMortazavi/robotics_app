import json
import math
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from control.training import TrainingError, predict, train


def write_episode(path: Path, frames: int = 400, **info) -> None:
    """A circular movement. The next position depends only on the current one, so it can be learned."""
    with path.open('w', encoding='utf-8') as file:
        for frame in range(frames):
            joints = [
                (math.sin if joint % 2 else math.cos)(frame * 0.05) * (0.1 + 0.05 * joint)
                for joint in range(6)
            ]
            record = {
                'episode_index': 0,
                'observation': {'joint_positions': joints},
                'action': joints,
                'info': info,
            }
            file.write(json.dumps(record) + '\n')


class TrainingTest(SimpleTestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.dataset = self.folder / 'circle.jsonl'

    def test_model_is_better_than_the_baseline(self) -> None:
        write_episode(self.dataset)
        result = train(str(self.dataset), str(self.folder / 'models'))
        self.assertEqual((result.training_pairs, result.validation_pairs), (319, 80))
        self.assertLess(result.validation_error, result.baseline_error * 0.5)
        self.assertFalse(result.simulated_data)

    def test_saved_model_predicts_the_next_step(self) -> None:
        write_episode(self.dataset)
        result = train(str(self.dataset), str(self.folder))
        frames = [json.loads(line)['action'] for line in self.dataset.open(encoding='utf-8')]
        for value, expected in zip(predict(result.model_path, frames[100]), frames[101]):
            self.assertAlmostEqual(value, expected, delta=0.01)

    def test_simulated_recordings_are_marked(self) -> None:
        write_episode(self.dataset, simulated=True)
        self.assertTrue(train(str(self.dataset), str(self.folder), epochs=1).simulated_data)

    def test_unusable_datasets_are_rejected(self) -> None:
        write_episode(self.dataset, frames=10)
        with self.assertRaisesMessage(TrainingError, 'at least 21 frames'):
            train(str(self.dataset), str(self.folder))
        self.dataset.write_text('{"timestamp": "2025-09-30"}\n', encoding='utf-8')
        with self.assertRaisesMessage(TrainingError, 'line 1'):
            train(str(self.dataset), str(self.folder))
        with self.assertRaisesMessage(TrainingError, 'not found'):
            train(str(self.folder / 'missing.jsonl'), str(self.folder))
