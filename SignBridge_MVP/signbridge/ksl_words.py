"""Kazakh-Russian Sign Language question words from two-hand trajectories."""

from pathlib import Path

import cv2
import numpy as np
from PySide6.QtGui import QImage


WORDS = {
    "gde": "қайда",
    "kak": "қалай",
    "kakoi": "қандай",
    "kogda": "қашан",
    "kotoriy": "қайсы",
    "kto": "кім",
    "kuda": "қай жаққа",
    "skolko": "қанша",
    "what": "не",
    "zachem": "не үшін",
}
WORDS_DIR = Path(__file__).resolve().parents[1] / "src" / "assets" / "models" / "sign_video" / "ksl"
TIP_INDICES = np.array([4, 8, 12, 16, 20])
FINGER_BASES = np.array([2, 5, 9, 13, 17])
PAIRS = np.triu_indices(5, 1)


def sequence_features(observations):
    """Summarize handshape and wrist movement, including each sign's temporal order."""
    hands = np.asarray(observations, dtype=np.float32).reshape(-1, 21, 2)
    hands = hands[np.isfinite(hands).all(axis=(1, 2)) & (np.abs(hands).max(axis=(1, 2)) > 0.001)]
    if len(hands) < 3:
        return None
    # Camera x/y positions are relative to the full, undistorted frame.
    wrists = hands[:, 0]
    left = wrists[:, 0] < 0.5
    features = []
    for mask, direction in ((left, 1), (~left, -1)):
        selected = hands[mask]
        if not len(selected):
            features.append(np.zeros(156, dtype=np.float32))
            continue
        wrist = selected[:, 0]
        centered = selected - wrist[:, None]
        # Palm length handles variation in distance to the webcam.
        scale = np.maximum(np.linalg.norm(centered[:, [5, 9, 13, 17]], axis=2).mean(axis=1), 0.008)
        local = np.clip(centered / scale[:, None, None], -4, 4)
        local[:, :, 0] *= direction
        tips = local[:, TIP_INDICES]
        bases = local[:, FINGER_BASES]
        relative_tips = tips[:, PAIRS[0]] - tips[:, PAIRS[1]]
        fingertip_gaps = np.linalg.norm(relative_tips, axis=2)
        extension = np.linalg.norm(tips - bases, axis=2)
        shape = np.concatenate((tips.reshape(len(tips), 10), extension, fingertip_gaps), axis=1)
        # Divide the trajectory into early/middle/late observations.
        phases = np.array_split(np.arange(len(selected)), 3)
        means = [shape[phase].mean(axis=0) if len(phase) else shape[-1] for phase in phases]
        wrist_features = np.concatenate((wrist.mean(axis=0), wrist.std(axis=0), wrist[-1] - wrist[0]))
        features.append(np.concatenate((*means, shape.mean(axis=0), shape.std(axis=0),
                                        np.ptp(shape, axis=0), wrist_features)))
    return np.concatenate(features).astype(np.float32)


class KslWordModel:
    def __init__(self):
        import mediapipe as mp

        self.classifier = cv2.ml.RTrees_load(str(WORDS_DIR / "questions.xml.gz"))
        self.hands = mp.solutions.hands.Hands(
            static_image_mode=True, max_num_hands=2, model_complexity=1, min_detection_confidence=0.4
        )
        self.labels = tuple(WORDS.values())

    def prepare_frame(self, image: QImage):
        if image.isNull():
            raise ValueError("Камерадан бос кадр келді.")
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        rows = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
        pixels = rows[:, : rgb.width() * 3].reshape(rgb.height(), rgb.width(), 3)
        # Detection needs the scene aspect ratio because training stored normalized x/y.
        return np.array(pixels, dtype=np.uint8, copy=True, order="C")

    def scores(self, frames):
        if len(frames) != 20:
            raise ValueError("Қазақша сөзді тануға 20 кадр қажет.")
        if not frames or all(np.array_equal(frames[0], frame) for frame in frames[1:]):
            return None
        observations = []
        detected = 0
        for frame in frames:
            result = self.hands.process(frame)
            for hand in result.multi_hand_landmarks or ():
                observations.append([(p.x, p.y) for p in hand.landmark])
            if result.multi_hand_landmarks:
                detected += 1
        if detected < 5:
            return None
        return self.scores_for_landmarks(observations)

    def scores_for_landmarks(self, observations):
        features = sequence_features(observations)
        if features is None:
            return None
        votes = self.classifier.getVotes(features[None], 0)
        scores = np.zeros(len(self.labels), dtype=np.float64)
        scores[votes[0]] = votes[1] / votes[1].sum()
        return scores
