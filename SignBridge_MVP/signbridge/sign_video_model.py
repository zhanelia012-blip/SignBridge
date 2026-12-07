"""Offline, CPU inference for isolated Kazakh, Russian and American sign clips."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtGui import QImage

from .ksl_alphabet import ALPHABET, FRAME_COUNT as ALPHABET_FRAME_COUNT, THRESHOLD as ALPHABET_THRESHOLD

ASSETS = Path(__file__).resolve().parents[1] / "src" / "assets" / "models" / "sign_video"
IMAGE_SIZE = 224
ASL_MEAN = np.array([123.675, 116.28, 103.53], dtype=np.float32)
ASL_STD = np.array([58.395, 57.12, 57.375], dtype=np.float32)


@dataclass(frozen=True)
class SignModelSpec:
    title: str
    frame_count: int
    fps: int
    class_count: int
    threshold: float
    background_id: int
    filename: str


MODEL_SPECS = {
    "ksl": SignModelSpec("Қазақстан ым тілі · сұрау сөздері", 20, 12, 10, 0.65, -1, "questions.xml.gz"),
    "ksl_alpha": SignModelSpec("Қазақ дактиль әліпбиі", ALPHABET_FRAME_COUNT, 10, len(ALPHABET),
                              ALPHABET_THRESHOLD, -1, "classifier.npz"),
    "rsl": SignModelSpec("Орыс ым тілі (РЖЯ)", 32, 25, 1598, 0.5, 14, "S3D.onnx"),
    "asl": SignModelSpec("Америкалық ым тілі (ASL)", 16, 15, 102, 0.6, 0, "mobilenet_demostand_en.onnx"),
}


@dataclass(frozen=True)
class SignCandidate:
    label: str
    confidence: float


def load_labels(key: str) -> tuple[str, ...]:
    spec = MODEL_SPECS[key]
    if key == "ksl_alpha":
        return ALPHABET
    labels_path = ASSETS / key / "labels.tsv"
    lines = labels_path.read_text(encoding="utf-8").splitlines()
    labels = {}
    for line in lines:
        index, label = line.split("\t", 1)
        labels[int(index)] = label.strip()
    expected_size = spec.class_count + int(spec.background_id >= 0)
    if sorted(labels) != list(range(expected_size)):
        raise ValueError(f"Модель сөздігін тексеріңіз ({labels_path.name}).")
    return tuple(labels[i] for i in range(len(labels)))


class SignVideoModel:
    """Create on a worker, then reuse its session for successive windows."""

    def __init__(self, key: str):
        self.key = key
        self.spec = MODEL_SPECS[key]
        self.delegate = None
        self._review_detector = None
        if key == "ksl_alpha":
            from .ksl_alphabet import KslAlphabetModel

            self.delegate = KslAlphabetModel()
            self.labels = ALPHABET
            return
        if key == "ksl":
            from .ksl_words import KslWordModel

            self.delegate = KslWordModel()
            self.labels = self.delegate.labels
            return

        import onnxruntime as ort

        self.labels = load_labels(key)
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        options.inter_op_num_threads = 1
        path = ASSETS / key / self.spec.filename
        self.session = ort.InferenceSession(
            str(path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        self.input_name = self.session.get_inputs()[0].name
        self.output_name = self.session.get_outputs()[0].name

    def prepare_frame(self, image: QImage) -> np.ndarray:
        if self.delegate is not None:
            return self.delegate.prepare_frame(image)
        if image.isNull():
            raise ValueError("Камерадан бос кадр келді.")
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        rows = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
        pixels = rows[:, : rgb.width() * 3].reshape(rgb.height(), rgb.width(), 3)
        if self.key == "rsl":
            # The released Easy_sign Streamlit frontend resizes RGB directly to a square.
            return cv2.resize(pixels, (IMAGE_SIZE, IMAGE_SIZE), interpolation=cv2.INTER_LINEAR)

        # The ASL tutor fits the full frame within a gray square, keeping both hands visible.
        scale = IMAGE_SIZE / max(rgb.width(), rgb.height())
        width = max(1, round(rgb.width() * scale))
        height = max(1, round(rgb.height() * scale))
        scaled = cv2.resize(pixels, (width, height), interpolation=cv2.INTER_LINEAR)
        top = (IMAGE_SIZE - height) // 2
        left = (IMAGE_SIZE - width) // 2
        padded = np.full((IMAGE_SIZE, IMAGE_SIZE, 3), 114, dtype=np.uint8)
        padded[top : top + height, left : left + width] = scaled
        return padded

    def _scores(self, frames) -> np.ndarray | None:
        if self.delegate is not None:
            return self.delegate.scores(frames)
        if len(frames) != self.spec.frame_count:
            raise ValueError(f"Осы модельге {self.spec.frame_count} кадр қажет.")
        sequence = np.stack(frames)
        if sequence.shape[1:] != (IMAGE_SIZE, IMAGE_SIZE, 3) or sequence.dtype != np.uint8:
            raise ValueError("Кадрларды алдымен prepare_frame арқылы дайындаңыз.")
        # A frozen camera can yield a confident sign. Exact duplicates across the
        # entire window contain no independent camera observations.
        if np.all(sequence == sequence[0]):
            return None
        clip = sequence.astype(np.float32)
        if self.key == "rsl":
            clip /= 255
            tensor = clip.transpose(3, 0, 1, 2)[None]
        else:
            clip -= ASL_MEAN
            clip /= ASL_STD
            tensor = clip.transpose(0, 3, 1, 2)[None]
        output = self.session.run([self.output_name], {self.input_name: np.ascontiguousarray(tensor)})[0]
        scores = output.reshape(-1)
        if scores.size != len(self.labels) or not np.isfinite(scores).all():
            raise ValueError("Модель нәтижесі сөздікке сәйкес келмеді.")
        if self.key == "rsl":
            scores = np.exp(scores - scores.max())
            scores /= scores.sum()
        return scores

    def classify(self, frames) -> SignCandidate | None:
        if self.key == "ksl_alpha":
            return self.delegate.classify(frames)
        scores = self._scores(frames)
        if scores is None:
            return None
        index = int(scores.argmax())
        confidence = float(scores[index])
        if index == self.spec.background_id or confidence < self.spec.threshold:
            return None
        return SignCandidate(self.labels[index], confidence)

    def _visible_hand(self, frames) -> bool:
        # A non-background video-model guess alone is weak evidence on an empty
        # room. Confirm a hand before offering low-confidence words to a person.
        if self._review_detector is None:
            import mediapipe as mp

            self._review_detector = mp.solutions.hands.Hands(
                static_image_mode=True, max_num_hands=2, model_complexity=0, min_detection_confidence=0.45
            )
        for fraction in (0.5, 0.25, 0.75):
            sample = frames[round((len(frames) - 1) * fraction)]
            if self._review_detector.process(sample).multi_hand_landmarks:
                return True
        return False

    def predict_review(self, frames) -> tuple[SignCandidate | None, tuple[SignCandidate, ...]]:
        """One inference pass. Tentative alternatives require visible hands."""
        if self.key == "ksl_alpha":
            # The archive and webcam domains differ substantially. Every proposed
            # letter or editing command must be chosen explicitly by the signer.
            return None, self.delegate.rank(frames, limit=3)
        else:
            scores = self._scores(frames)
            if scores is None or int(scores.argmax()) == self.spec.background_id:
                return None, ()
            indices = np.argsort(-scores)
            lexical = indices[indices != self.spec.background_id][:3]
            options = tuple(SignCandidate(self.labels[i], float(scores[i])) for i in lexical)
        if not options:
            return None, ()
        plausible = tuple(candidate for candidate in options if candidate.confidence >= 0.1)
        if plausible and self.key in ("rsl", "asl") and not self._visible_hand(frames):
            return None, ()
        if options[0].confidence >= self.spec.threshold:
            return options[0], ()
        return None, plausible

    def rank(self, frames, limit: int = 3) -> tuple[SignCandidate, ...]:
        """Diagnostic lexical guesses, including guesses below the acceptance threshold."""
        if self.key == "ksl_alpha":
            return self.delegate.rank(frames, limit)
        scores = self._scores(frames)
        if scores is None or limit <= 0:
            return ()
        indices = np.argsort(-scores)
        lexical = indices[indices != self.spec.background_id][:limit]
        return tuple(SignCandidate(self.labels[i], float(scores[i])) for i in lexical)
