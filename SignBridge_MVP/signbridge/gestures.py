"""On-device hand pose inference and stable camera input."""

from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from math import dist, sqrt
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage


MODEL = Path(__file__).resolve().parent.parent / "src" / "assets" / "models" / "gestures" / "gesture_recognizer.task"

# These seven app shortcuts are deliberately explicit and editable after recognition.
GESTURES = {
    "Open_Palm": ("✋", "Ашық алақан", "Сәлеметсіз бе!"),
    "Thumb_Up": ("👍", "Бас бармақ жоғары", "Иә."),
    "Thumb_Down": ("👎", "Бас бармақ төмен", "Жоқ."),
    "Closed_Fist": ("✊", "Жұдырық", "Тоқтаңыз."),
    "Pointing_Up": ("☝", "Сұқ саусақ жоғары", "Сұрағым бар."),
    "Victory": ("✌", "Екі саусақ жоғары", "Екі."),
    "ILoveYou": ("🤟", "Бас бармақ, сұқ саусақ және шынашақ жоғары", "Мен сізді жақсы көремін."),
}


class StableSelection:
    """Select a held target once; briefly dropped frames should not retype it."""

    def __init__(self, hold=0.65, release=0.35):
        self.hold = hold
        self.release = release
        self.reset()

    def reset(self):
        self.candidate = None
        self.since = 0.0
        self.last_seen = None
        self.latched = None

    def update(self, target, timestamp):
        if self.last_seen is not None and timestamp - self.last_seen > self.release:
            self.reset()
        if target is None:
            self.candidate = None
            return None
        self.last_seen = timestamp
        if target != self.candidate:
            self.candidate, self.since = target, timestamp
        if target != self.latched and timestamp - self.since >= self.hold:
            self.latched = target
            return target
        return None


class PhraseSelection:
    """Confirm a moving sequence with several reliable frames from each pose."""

    def __init__(self, fast=True):
        self.hold = 0.065 if fast else 0.32
        self.minimum_frames = 3 if fast else 5
        self.release = 0.14 if fast else 0.24
        self.reset()

    def reset(self):
        self.candidate = self.latched = None
        self.frames = 0
        self.since = 0.0
        self.last_frame = self.neutral_since = None

    def update(self, target, timestamp):
        if self.last_frame is not None and timestamp - self.last_frame > 0.32:
            # An overloaded camera supplies no evidence of a deliberate release.
            self.candidate = self.neutral_since = None
        self.last_frame = timestamp
        if target is None:
            if self.neutral_since is None:
                self.neutral_since = timestamp
            if timestamp - self.neutral_since >= 0.075:
                self.candidate = None
            if timestamp - self.neutral_since >= self.release:
                self.latched = None
            return None
        self.neutral_since = None
        if target != self.candidate:
            self.candidate, self.since, self.frames = target, timestamp, 1
        else:
            self.frames += 1
        if target != self.latched and self.frames >= self.minimum_frames and timestamp-self.since >= self.hold:
            self.latched = target
            return target
        return None


@dataclass(frozen=True)
class HandReading:
    gesture: str | None
    score: float
    fingertip: tuple[float, float] | None
    timestamp: float
    features: tuple[float, ...] | None = None
    reserved: str | None = None


def hand_shape(landmarks):
    """Scale- and rotation-independent distances between joints and fingertips."""
    points = [(p.x, p.y, p.z) for p in landmarks]
    scale = (dist(points[0], points[9]) + dist(points[5], points[17])) / 2
    if scale < 1e-5:
        return None
    joints = (0, 3, 4, 5, 6, 8, 9, 10, 12, 13, 14, 16, 17, 18, 20)
    return tuple(dist(points[a], points[b]) / scale for a, b in combinations(joints, 2))


def shape_distance(a, b):
    return dist(a, b) / sqrt(len(a))


def mean_shape(samples):
    return tuple(sum(values) / len(samples) for values in zip(*samples))


class PersonalSigns:
    def __init__(self):
        self.examples = {}

    def add(self, phrase, examples):
        phrase = phrase.strip()
        if not phrase or len(examples) != 3:
            raise ValueError("Сөзді жазып, қимылдың үш үлгісін қосыңыз.")
        spread = max(shape_distance(a, b) for a, b in combinations(examples, 2))
        if spread > 0.20:
            raise ValueError("Үш үлгі бір-біріне ұқсамады. Бір қимылды қайтадан көрсетіңіз.")
        for other, (prototypes, _) in self.examples.items():
            if other.casefold() == phrase.casefold():
                raise ValueError("Бұл сөз бұрын үйретілген. Басқа сөз жазыңыз.")
            if min(shape_distance(a, b) for a in examples for b in prototypes) < 0.18:
                raise ValueError(f"Қимыл «{other}» белгісіне ұқсас. Басқа қимыл таңдаңыз.")
        self.examples[phrase] = (tuple(examples), min(0.16, max(0.085, spread + 0.04)))

    def match(self, features):
        if features is None:
            return None
        scores = sorted((min(shape_distance(features, p) for p in prototypes), phrase, threshold)
                        for phrase, (prototypes, threshold) in self.examples.items())
        if not scores:
            return None
        best, phrase, threshold = scores[0]
        if best > threshold or (len(scores) > 1 and scores[1][0] - best < 0.04):
            return None
        return phrase

    def clear(self):
        self.examples.clear()


class GestureModel:
    def __init__(self):
        import mediapipe as mp

        self.mp = mp
        self.timestamp_ms = -1
        options = mp.tasks.vision.GestureRecognizerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_buffer=MODEL.read_bytes()),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=1,
        )
        self.model = mp.tasks.vision.GestureRecognizer.create_from_options(options)

    def read(self, image: QImage, timestamp: float) -> HandReading:
        import numpy as np

        if image.width() > 640 or image.height() > 640:
            image = image.scaled(640, 640, Qt.KeepAspectRatio, Qt.FastTransformation)
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        pixels = np.ndarray((rgb.height(), rgb.width(), 3), dtype=np.uint8,
                            buffer=rgb.constBits(), strides=(rgb.bytesPerLine(), 3, 1))
        frame = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(pixels))
        self.timestamp_ms = max(self.timestamp_ms + 1, round(timestamp * 1000))
        output = self.model.recognize_for_video(frame, self.timestamp_ms)
        if not output.hand_landmarks:
            return HandReading(None, 0.0, None, timestamp)
        gesture = output.gestures[0][0] if output.gestures and output.gestures[0] else None
        score = float(gesture.score) if gesture else 0.0
        label = gesture.category_name if gesture and gesture.category_name in GESTURES else None
        fingertip = None
        if label == "Pointing_Up" and score >= 0.50:
            tip = output.hand_landmarks[0][8]
            # A mirror-style pointer: moving one's hand right moves the highlight right.
            fingertip = (1.0 - tip.x, tip.y)
        shape = hand_shape(output.hand_world_landmarks[0]) if output.hand_world_landmarks else None
        return HandReading(label if score >= 0.65 else None, score, fingertip, timestamp,
                           shape, label if score >= 0.50 else None)

    def close(self):
        self.model.close()


class GestureWorker(QObject):
    reading = Signal(object)
    failed = Signal(str)
    ready = Signal()

    def __init__(self):
        super().__init__()
        self.frames = Queue(maxsize=1)
        self.finished = Event()
        self.thread = Thread(target=self._run, name="SignBridge hand recognition")

    def start(self):
        self.thread.start()

    def submit(self, image, timestamp):
        if self.finished.is_set():
            return
        # Keep the most recent waiting frame. An in-flight frame is owned by the worker.
        try:
            self.frames.get_nowait()
        except Empty:
            pass
        self.frames.put_nowait((image, timestamp))

    def stop(self):
        self.finished.set()

    def _run(self):
        model = None
        try:
            model = GestureModel()
            if self.finished.is_set():
                return
            self.ready.emit()
            while not self.finished.is_set():
                try:
                    image, timestamp = self.frames.get(timeout=0.15)
                except Empty:
                    continue
                result = model.read(image, timestamp)
                if not self.finished.is_set():
                    self.reading.emit(result)
        except Exception as error:
            if not self.finished.is_set():
                self.failed.emit(str(error))
        finally:
            if model is not None:
                model.close()
