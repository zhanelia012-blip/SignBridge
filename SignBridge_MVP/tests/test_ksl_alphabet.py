import unittest

import cv2
import numpy as np
from PySide6.QtGui import QImage

from signbridge.ksl_alphabet import (ALPHABET, DELETE, FRAME_COUNT, KslAlphabetModel,
                                     SPACE, _silhouette_feature, exemplar_path)


class KazakhAlphabetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model = KslAlphabetModel()

    def test_released_vocabulary_and_offline_images(self):
        self.assertEqual(len(set(ALPHABET)), 43)
        self.assertNotIn("Ё", ALPHABET)
        self.assertEqual(ALPHABET[-2:], (SPACE, DELETE))
        for label in ALPHABET:
            self.assertFalse(QImage(str(exemplar_path(label))).isNull(), label)

    def test_blank_frames_and_incomplete_capture(self):
        image = QImage(220, 170, QImage.Format.Format_RGB888)
        image.fill(0)
        self.assertIsNone(self.model.prepare_frame(image))
        self.assertEqual(self.model.rank([None] * FRAME_COUNT), ())
        with self.assertRaises(ValueError):
            self.model.classify([None])

    def test_real_photo_preparation_and_control_mask_classification(self):
        photo = QImage(str(exemplar_path("В")))
        # Exercise image resizing, extraction and ordering jointly using an attributed guide image.
        captured = [self.model.prepare_frame(photo.scaled(photo.width()+i, photo.height()+i))
                    for i in range(FRAME_COUNT)]
        self.assertEqual(self.model.classify(captured).label, "В")
        for label in (SPACE, DELETE):
            encoded = np.frombuffer(exemplar_path(label).read_bytes(), np.uint8)
            mask = cv2.imdecode(encoded, cv2.IMREAD_GRAYSCALE)
            feature = _silhouette_feature(cv2.resize(mask,(50,50),interpolation=cv2.INTER_NEAREST))
            self.assertEqual(self.model.classify([feature]*FRAME_COUNT).label, label)
