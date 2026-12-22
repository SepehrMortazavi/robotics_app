import tempfile
import time
from pathlib import Path
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from control import views
from control.models import Dataset, TrainingRun
from control.robot_utils import DatasetRecorder
from control.tests.test_training import write_episode


class PagesTest(TestCase):
    def test_all_pages_open_without_hardware(self) -> None:
        for name in (
            'home', 'connect', 'calibrate', 'visual_calibration', 'record', 'cameras', 'train',
            'ai_control', 'manipulation', 'robot_connection', 'dataset',
        ):
            with self.subTest(page=name):
                self.assertEqual(self.client.get(reverse(f'control:{name}')).status_code, 200)


class TrainingTest(TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        patcher = mock.patch.object(views, 'TRAINING_DIR', str(self.folder / 'models'))
        patcher.start()
        self.addCleanup(patcher.stop)

    def dataset(self, frames: int) -> Dataset:
        path = self.folder / 'episode.jsonl'
        write_episode(path, frames)
        return Dataset.objects.create(name='Circle', path=str(path))

    def start(self, dataset: Dataset) -> TrainingRun:
        with mock.patch.object(views.threading, 'Thread') as thread:
            response = self.client.post(
                reverse('control:train'), {'dataset_id': dataset.id, 'learning_rate': '0.001'}
            )
            self.assertRedirects(response, reverse('control:train'))
        run = TrainingRun.objects.get()
        self.assertEqual(thread.call_args.kwargs['args'], (run.id,))
        views.run_training(run.id)
        run.refresh_from_db()
        return run

    def test_training_and_dry_run(self) -> None:
        run = self.start(self.dataset(frames=200))
        self.assertEqual(run.status, 'COMPLETED')
        self.assertContains(self.client.get(reverse('control:train')), 'Baseline without a model')
        response = self.client.post(reverse('control:ai_control'), {'model': 'episode.pt'})
        self.assertContains(response, 'Nothing was sent to a robot')

    def test_failed_training_shows_the_reason(self) -> None:
        run = self.start(self.dataset(frames=5))
        self.assertEqual(run.status, 'FAILED')
        self.assertIn('at least 21 frames', run.training_log)

    def test_wrong_input_starts_nothing(self) -> None:
        for data in ({}, {'dataset_id': '99', 'learning_rate': '0.1'}, {'learning_rate': 'fast'}):
            self.assertEqual(self.client.post(reverse('control:train'), data).status_code, 400)
        self.assertFalse(TrainingRun.objects.exists())

    def test_dry_run_accepts_only_listed_models(self) -> None:
        response = self.client.post(
            reverse('control:ai_control'), {'model': '../../robot_config.json'}
        )
        self.assertContains(response, 'Please select a model')


class RecorderTest(TestCase):
    def test_recording_is_saved_and_marked_as_simulated(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            recorder = DatasetRecorder(folder)
            recorder.sample_rate = 200
            self.assertTrue(recorder.start_recording('My arm', '', ['robot_state'])[0])
            self.assertFalse(recorder.start_recording('Second', '', [])[0])
            time.sleep(0.2)
            self.assertTrue(recorder.stop_recording()[0])
            lines = Path(Dataset.objects.get().path).read_text(encoding='utf-8').splitlines()
        self.assertGreater(len(lines), 5)
        self.assertIn('"simulated": true', lines[0])
