"""Experimental Kazakh fingerspelling recognition from QazSL hand silhouettes."""

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


ASSET_DIR = Path(__file__).resolve().parents[1] / "src" / "assets" / "models" / "sign_video" / "ksl_alpha"
SPACE = "Бос орын"
DELETE = "Өшіру"
# The released classes.csv omits Ё. Keep the two editing commands distinct from letters.
ALPHABET = tuple("АӘБВГҒДЕЖЗИЙКҚЛМНҢОӨПРСТУҰҮФХҺЦЧШЩЪЫІЬЭЮЯ") + (SPACE, DELETE)
FRAME_COUNT = 8
THRESHOLD = 0.60


def exemplar_path(label):
    if label not in ALPHABET:
        return None
    return ASSET_DIR / "examples" / f"{ALPHABET.index(label):02}.png"


def _silhouette_feature(mask):
    """Fit the largest connected foreground into a square, preserving direction and aspect."""
    _, binary = cv2.threshold(mask, 110, 255, cv2.THRESH_BINARY)
    count, regions, stats, _ = cv2.connectedComponentsWithStats(binary)
    if count < 2:
        return None
    index = int(stats[1:, cv2.CC_STAT_AREA].argmax() + 1)
    x, y, w, h, area = stats[index]
    if min(w, h) < 3 or area < 16:
        return None
    crop = (regions[y:y+h, x:x+w] == index).astype(np.float32)
    factor = 30.0 / max(w, h)
    target_w, target_h = max(1, round(w * factor)), max(1, round(h * factor))
    fitted = np.zeros((32, 32), dtype=np.float32)
    left, top = (32 - target_w) // 2, (32 - target_h) // 2
    fitted[top:top+target_h, left:left+target_w] = cv2.resize(
        crop, (target_w, target_h), interpolation=cv2.INTER_AREA)
    pixels = cv2.resize(fitted, (16, 16), interpolation=cv2.INTER_AREA).ravel()
    # Both occupied area and the outline distinguish closely related handshapes.
    dx = cv2.Sobel(fitted, cv2.CV_32F, 1, 0, ksize=3)
    dy = cv2.Sobel(fitted, cv2.CV_32F, 0, 1, ksize=3)
    magnitude, angle = cv2.cartToPolar(dx, dy, angleInDegrees=True)
    orientation = np.floor(angle / 45).astype(np.int32) % 8
    cell_ids = np.arange(4).repeat(8)
    bins = (cell_ids[:, None] * 4 + cell_ids[None, :]) * 8 + orientation
    gradient = np.sqrt(np.bincount(bins.ravel(), magnitude.ravel(), minlength=128)).astype(np.float32)
    features = np.concatenate((pixels / max(np.linalg.norm(pixels), 1e-6),
                               gradient / max(np.linalg.norm(gradient), 1e-6) * 0.85))
    return features / np.linalg.norm(features)


def _camera_silhouette(rgb, points):
    """Segment a hand around detected landmarks using local chroma and palm geometry."""
    height, width = rgb.shape[:2]
    if not np.isfinite(points).all():
        return None
    low, high = points.min(axis=0), points.max(axis=0)
    span = float(max(high - low))
    if span < 30:
        return None
    padding = span * .17
    left, top = np.maximum(0, np.floor(low - padding)).astype(int)
    right, bottom = np.minimum((width, height), np.ceil(high + padding)).astype(int)
    if min(right - left, bottom - top) < 12:
        return None
    ratio = min(1.0, 160 / max(bottom - top, right - left))
    roi = cv2.resize(rgb[top:bottom, left:right], None, fx=ratio, fy=ratio)
    coordinates = np.rint((points - (left, top)) * ratio).astype(np.int32)
    span *= ratio
    h, w = roi.shape[:2]
    coordinates[:, 0] = np.clip(coordinates[:, 0], 0, w-1)
    coordinates[:, 1] = np.clip(coordinates[:, 1], 0, h-1)
    # Sample each individual's skin colour instead of assuming a fixed skin-tone range.
    ys, xs = coordinates[:, 1], coordinates[:, 0]
    chroma = cv2.cvtColor(roi, cv2.COLOR_RGB2YCrCb)[:, :, 1:].astype(np.float32)
    colors = chroma[ys, xs]
    center = np.median(colors, axis=0)
    scales = np.maximum(np.median(abs(colors - center), axis=0)*2.5, (10, 9))
    distance = (((chroma - center) / scales) ** 2).sum(axis=-1)
    hull = np.zeros((h,w), dtype=np.uint8)
    cv2.fillConvexPoly(hull, cv2.convexHull(coordinates), 255)
    radius = max(2, round(span * .09))
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2*radius+1, 2*radius+1))
    envelope = cv2.dilate(hull, kernel)
    mask = np.where((envelope > 0) & (distance < 4.4), 255, 0).astype(np.uint8)
    # Limit the forearm just below the wrist. The training masks stop at the hand.
    axis = (coordinates[[5, 9, 13, 17]].mean(axis=0) - coordinates[0]).astype(float)
    norm = max(np.linalg.norm(axis), 1.)
    grid_y, grid_x = np.ogrid[:h, :w]
    along = ((grid_x - coordinates[0, 0]) * axis[0] + (grid_y - coordinates[0, 1]) * axis[1]) / norm
    mask[along < -span*.05] = 0
    mask = cv2.medianBlur(mask, 3)
    if (mask > 0).mean() > .85 or np.count_nonzero(mask[ys, xs]) < 12:
        return None
    return mask


@dataclass
class PreparedHand:
    outline: np.ndarray | None
    joints: np.ndarray


def _joint_features(xyz):
    """Preserve palm direction while emphasizing the configuration of each finger."""
    xyz = np.asarray(xyz, dtype=np.float32)
    xyz = xyz - xyz[0]
    size = np.linalg.norm(xyz[[5, 9, 13, 17]], axis=1).mean()
    xyz = xyz / max(size, 1.e-6)
    xyz[:, 2] *= .65  # Monocular depth is noisier than image-space coordinates.
    local = (xyz[1:].reshape(5, 4, 3) - xyz[[1, 5, 9, 13, 17]][:, None]).reshape(-1, 3)
    return np.concatenate((xyz, local))


class KslAlphabetModel:
    """Vote across the hold phase of an isolated handshape, rejecting uncertain captures."""

    def __init__(self):
        with np.load(ASSET_DIR / "classifier.npz", allow_pickle=False) as data:
            self.centers = data["centers"].astype(np.float32)
            if tuple(data["labels"].tolist()) != ALPHABET:
                raise ValueError("Дактиль моделінің сөздігін тексеріңіз.")
        with np.load(ASSET_DIR / "joint_references.npz", allow_pickle=False) as data:
            self.joints = data["joints"]
            self.joint_labels = data["indices"]
        self._detector = None

    def _hand_detector(self):
        if self._detector is None:
            import mediapipe as mp
            from .gestures import MODEL
            options = mp.tasks.vision.GestureRecognizerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_buffer=MODEL.read_bytes()),
                num_hands=1, running_mode=mp.tasks.vision.RunningMode.IMAGE,
                min_hand_detection_confidence=.25, min_hand_presence_confidence=.35)
            self._detector = mp.tasks.vision.GestureRecognizer.create_from_options(options)
        return self._detector

    def _landmarks(self, pixels, padding):
        import mediapipe as mp
        height, width = pixels.shape[:2]
        pad = round(max(width, height) * padding)
        if pad:
            pixels = cv2.copyMakeBorder(pixels, pad, pad, pad, pad, cv2.BORDER_CONSTANT,
                                        value=pixels[0, 0].tolist())
        result = self._hand_detector().recognize(mp.Image(image_format=mp.ImageFormat.SRGB, data=pixels))
        if not result.hand_landmarks:
            return None
        return np.array([(p.x*(width + 2*pad)-pad, p.y*(height + 2*pad)-pad, p.z*(width + 2*pad))
                         for p in result.hand_landmarks[0]], dtype=np.float32)

    def prepare_frame(self, image):
        from PySide6.QtGui import QImage
        if image.isNull():
            raise ValueError("Камерадан бос кадр келді.")
        rgb = image.convertToFormat(QImage.Format.Format_RGB888)
        rows = np.frombuffer(rgb.constBits(), dtype=np.uint8).reshape(rgb.height(), rgb.bytesPerLine())
        pixels = np.ascontiguousarray(rows[:, :rgb.width()*3].reshape(rgb.height(), rgb.width(), 3))
        for padding in (0, .25, .65):
            xyz = self._landmarks(pixels, padding)
            if xyz is not None:
                mask = _camera_silhouette(pixels, xyz[:, :2])
                return PreparedHand(_silhouette_feature(mask) if mask is not None else None, _joint_features(xyz))
        return None

    def _probabilities(self, frames):
        if len(frames) != FRAME_COUNT:
            raise ValueError(f"Осы модельге {FRAME_COUNT} кадр қажет.")
        hands = [f for f in frames if isinstance(f, PreparedHand)]
        features = [h.outline for h in hands if h.outline is not None]
        # Direct silhouette input is also used to evaluate the original QazSL PNG split.
        features += [f for f in frames if isinstance(f, np.ndarray) and f.shape == (self.centers.shape[-1],)]
        if max(len(features), len(hands)) < FRAME_COUNT // 2:
            return None
        if len(features) >= FRAME_COUNT // 2:
            flat = self.centers.reshape(-1, self.centers.shape[-1])
            similarities = cv2.gemm(np.asarray(features, dtype=np.float32), flat, 1, None, 0,
                                    flags=cv2.GEMM_2_T).reshape(len(features), len(ALPHABET), -1).max(axis=-1)
            similarities = np.median(similarities, axis=0)
        else:
            similarities = np.zeros(len(ALPHABET))
        logits = (similarities - 1.) * 165.
        if len(hands) >= FRAME_COUNT // 2:
            # Reference photos contribute an independent measurement from finger joints.
            # Allow both hands by reflecting the horizontal coordinate only.
            joints = np.median(np.stack([h.joints for h in hands]), axis=0)
            direct = np.square(self.joints-joints).sum(axis=2).mean(axis=1)
            mirrored = np.square(self.joints-joints * (-1., 1., 1.)).sum(axis=2).mean(axis=1)
            by_label = np.full(len(ALPHABET), np.inf)
            np.minimum.at(by_label, self.joint_labels, np.sqrt(np.minimum(direct, mirrored)))
            geometry_logits = -by_label * 30.
            logits = np.maximum(logits, geometry_logits)
            if similarities.max() < .92 and by_label.min() > .42:
                return None
        elif similarities.max() < .92:
            return None
        scores = np.exp(logits-logits.max())
        return scores / scores.sum()

    def rank(self, frames, limit=3):
        from .sign_video_model import SignCandidate
        scores = self._probabilities(frames)
        if scores is None or limit <= 0:
            return ()
        return tuple(SignCandidate(ALPHABET[i], float(scores[i])) for i in np.argsort(-scores)[:limit])

    def classify(self, frames):
        ranked = self.rank(frames, 1)
        return ranked[0] if ranked and ranked[0].confidence >= THRESHOLD else None
