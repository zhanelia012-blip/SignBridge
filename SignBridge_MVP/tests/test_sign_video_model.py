import os
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PySide6.QtGui import QColor, QImage

from signbridge.sign_video_model import SignVideoModel, load_labels


class SignVideoModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.models = {key: SignVideoModel(key) for key in ("ksl", "rsl", "asl")}

    def test_vocabulary_matches_checkpoint_and_background(self):
        for key, count, background in (("rsl", 1598, "no"), ("asl", 102, "---")):
            model = self.models[key]
            self.assertEqual(len(set(model.labels)), count + 1)
            self.assertEqual(model.labels[model.spec.background_id], background)
        self.assertIn("no", self.models["asl"].labels[1:])
        self.assertEqual(self.models["ksl"].labels, load_labels("ksl"))
        self.assertEqual(len(load_labels("ksl")), 10)
        self.assertEqual(len(load_labels("ksl_alpha")), 43)

    def test_capture_rgb_stride_letterbox_and_independent_frame(self):
        image = QImage(319, 159, QImage.Format.Format_RGB888)
        image.fill(QColor(231, 79, 34))
        rsl = self.models["rsl"].prepare_frame(image)
        asl = self.models["asl"].prepare_frame(image)
        image.fill(QColor("black"))
        np.testing.assert_array_equal(rsl[0, 0], (231, 79, 34))
        np.testing.assert_array_equal(asl[112, 112], (231, 79, 34))
        np.testing.assert_array_equal(asl[0, 0], (114, 114, 114))

    def test_rejects_incomplete_and_frozen_capture(self):
        frame = np.zeros((224, 224, 3), dtype=np.uint8)
        for model in self.models.values():
            with self.assertRaises(ValueError):
                model.classify([frame])
            self.assertIsNone(model.classify([frame] * model.spec.frame_count))
            self.assertEqual(model.predict_review([frame] * model.spec.frame_count), (None, ()))

    def test_review_never_offers_background_or_a_guess_without_a_visible_hand(self):
        model = self.models["asl"]
        scores = np.zeros(len(model.labels))
        scores[1:4] = (0.45, 0.30, 0.25)
        with patch.object(model, "_scores", return_value=scores) as infer:
            with patch.object(model, "_visible_hand", return_value=False):
                self.assertEqual(model.predict_review([]), (None, ()))
                infer.assert_called_once()
            with patch.object(model, "_visible_hand", return_value=True):
                candidate, options = model.predict_review([])
                self.assertIsNone(candidate)
                self.assertEqual(len(options), 3)
            scores[model.spec.background_id] = 0.7
            self.assertEqual(model.predict_review([]), (None, ()))

    def test_each_checkpoint_executes_and_outputs_a_distribution(self):
        for key in ("rsl", "asl"):
            model = self.models[key]
            frames = [np.full((224, 224, 3), i, dtype=np.uint8) for i in range(model.spec.frame_count)]
            scores = model._scores(frames)
            self.assertEqual(scores.shape, (len(model.labels),))
            self.assertAlmostEqual(float(scores.sum()), 1.0, places=4)
            self.assertGreaterEqual(float(scores.min()), 0.0)

    @unittest.skipUnless(os.environ.get("SIGNBRIDGE_SIGN_SAMPLES"), "Public reference videos are optional.")
    def test_public_labeled_signs_end_to_end(self):
        sample_dir = Path(os.environ["SIGNBRIDGE_SIGN_SAMPLES"])
        examples = (
            ("ksl", "ksl_kuda.mp4", "қай жаққа"),
            ("rsl", "fe17278e-1357-4800-b7b6-084458adb224.mp4", "школа"),
            ("asl", "asl_computer.mp4", "computer"),
        )
        for key, filename, expected in examples:
            with self.subTest(key=key, expected=expected):
                model = self.models[key]
                path = sample_dir / filename
                self.assertTrue(path.is_file(), str(path))
                cap = cv2.VideoCapture(str(path))
                try:
                    fps = cap.get(cv2.CAP_PROP_FPS)
                    count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                    self.assertGreater(fps, 0)
                    self.assertGreater(count, 0)
                    positions = (np.arange(model.spec.frame_count) - (model.spec.frame_count - 1) / 2)
                    positions = (count - 1) / 2 + positions * fps / model.spec.fps
                    indices = np.rint(np.clip(positions, 0, count - 1)).astype(int)
                    frames = []
                    for i in range(count):
                        ok, bgr = cap.read()
                        self.assertTrue(ok)
                        repeats = np.count_nonzero(indices == i)
                        if repeats:
                            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                            h, w = rgb.shape[:2]
                            image = QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888)
                            frames.extend([model.prepare_frame(image)] * repeats)
                finally:
                    cap.release()
                candidate, alternatives = model.predict_review(frames)
                self.assertIsNotNone(candidate)
                self.assertEqual(candidate.label, expected)
                self.assertGreaterEqual(candidate.confidence, model.spec.threshold)
                self.assertFalse(alternatives)
