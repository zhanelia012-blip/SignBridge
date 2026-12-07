"""Rebuild the small QazSL silhouette classifier and its blocked holdout report.

Run from the project directory with: python src/assets/models/sign_video/ksl_alpha/train.py path/to/ksl_dataset_png.zip
An optional second argument points to the published Figure 1 PNG for the colour guide.
"""

import csv
import hashlib
import io
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))
from signbridge.ksl_alphabet import (ALPHABET, ASSET_DIR, DELETE, SPACE, THRESHOLD, KslAlphabetModel,
                                     _joint_features, _silhouette_feature, exemplar_path)


def mask_signature(mask):
    original = np.packbits(mask > 110).tobytes()
    flipped = np.packbits(mask[:, ::-1] > 110).tobytes()
    return min(original, flipped)


def guide_photos(path):
    from PIL import Image
    image = Image.open(path).convert("RGB")
    columns = [(18,143), (168,293), (309,431), (450,571), (589,712), (734,847), (872,991), (1008,1129)]
    rows = [(17,155), (186,323), (357,495), (528,662), (695,831)]
    letters = "АӘБВГҒДЕЁЖЗИЙКҚЛМНҢОӨПРСТУҰҮФХҺЦЧШЩЫІЭЮЯ"
    # Original 1983x1501. Coordinates below are measured on a 1150px-wide preview.
    ratio = image.width / 1150
    for i, label in enumerate(letters):
        if label not in ALPHABET:
            continue
        x1, x2 = columns[i % len(columns)]
        y1, y2 = rows[i // len(columns)]
        crop = image.crop(tuple(round(v * ratio) for v in (x1,y1,x2,y2)))
        crop.save(exemplar_path(label))


def train_joint_references():
    """Extract reference joints from the 39 coloured, labelled guide photos."""
    from PIL import Image
    model = object.__new__(KslAlphabetModel)
    model._detector = None
    indices, joints = [], []
    for i,label in enumerate(ALPHABET):
        if label in ("Ъ","Ь",SPACE,DELETE):
            continue
        pixels = np.asarray(Image.open(exemplar_path(label)).convert("RGB"))
        h, w = pixels.shape[:2]
        for degrees in (0,15,-15,90,180,270):
            transform = cv2.getRotationMatrix2D((w/2,h/2), degrees, .85)
            rotated = cv2.warpAffine(pixels, transform, (w,h), borderValue=pixels[0,0].tolist())
            for pad in (.2,.65):
                xyz = model._landmarks(rotated,pad)
                if xyz is not None:
                    xyz[:,:2] = cv2.transform(xyz[None,:,:2],cv2.invertAffineTransform(transform))[0]
                    xyz[:,2] /= .85
                    indices.append(i)
                    joints.append(_joint_features(xyz))
    if model._detector is not None:
        model._detector.close()
    np.savez_compressed(ASSET_DIR / "joint_references.npz", joints=np.array(joints),indices=np.array(indices))


def main():
    archive = Path(sys.argv[1])
    if hashlib.md5(archive.read_bytes()).hexdigest() != "5186caada2918cf5b044698173fac942":
        raise ValueError("Expected QazSL v1, Zenodo 22830162.")
    (ASSET_DIR / "examples").mkdir(exist_ok=True)
    cv2.setNumThreads(2)
    cv2.setRNGSeed(261201)
    prototypes, validation, heldout = [], [], []
    totals = dict(train=0, validation=0, heldout=0)
    with ZipFile(archive) as z:
        reader = csv.DictReader(io.StringIO(z.read("ksl_dataset_png/classes.csv").decode()))
        mapping = {{"space": SPACE, "delete": DELETE}.get(row["label"], row["label"]): row["class_id"] for row in reader}
        for class_index, label in enumerate(ALPHABET):
            ids = mapping[label]
            seen, training = set(), []
            splits = (("train", range(1, 751, 2)), ("validation", range(801, 901, 2)),
                      ("heldout", range(951, 1201, 3)))
            for name, numbers in splits:
                for number in numbers:
                    filename = f"ksl_dataset_png/gestures_png/{ids}/{number}.png"
                    mask = cv2.imdecode(np.frombuffer(z.read(filename), np.uint8), cv2.IMREAD_GRAYSCALE)
                    signature = mask_signature(mask)
                    if signature in seen:
                        continue
                    seen.add(signature)
                    feature = _silhouette_feature(mask)
                    if feature is None:
                        continue
                    if name == "train":
                        if not training:
                            enlarged = cv2.resize(mask,(200,200),interpolation=cv2.INTER_NEAREST)
                            cv2.imwrite(str(exemplar_path(label)), enlarged)
                        training.extend((feature, _silhouette_feature(cv2.flip(mask, 1))))
                    else:
                        (heldout if name == "heldout" else validation).append((feature, class_index))
                    totals[name] += 1
            data = np.array(training, dtype=np.float32)
            _, _, centers = cv2.kmeans(data, 36, None, (cv2.TERM_CRITERIA_COUNT, 18, 0), 1,
                                       cv2.KMEANS_PP_CENTERS)
            centers /= np.maximum(np.linalg.norm(centers, axis=1, keepdims=True), 1.e-6)
            prototypes.append(centers)
    centers = np.array(prototypes, dtype=np.float32)
    if len(sys.argv) == 3:
        guide_photos(sys.argv[2])
        train_joint_references()
    np.savez_compressed(ASSET_DIR / "classifier.npz", centers=centers, labels=np.array(ALPHABET))
    flat = centers.reshape(-1, centers.shape[-1])
    report = {"archive_md5": hashlib.md5(archive.read_bytes()).hexdigest(), "unaugmented_counts": totals,
              "class_count_including_commands": len(ALPHABET), "prototypes_per_class": centers.shape[1]}
    for name, samples in (("validation", validation), ("heldout", heldout)):
        X, expected = zip(*samples)
        sim = cv2.gemm(np.array(X), flat, 1, None, 0, flags=cv2.GEMM_2_T)
        scores = sim.reshape(len(X), len(ALPHABET), -1).max(axis=-1)
        maximum = scores.max(axis=1)
        predicted = scores.argmax(axis=1)
        logits = np.exp((scores-maximum[:,None])*165.)
        confidence = logits.max(axis=1)/logits.sum(axis=1)
        accepted = (maximum >= .92) & (confidence >= THRESHOLD)
        correct = predicted==np.array(expected)
        report[name] = {"n":len(samples), "top1":float(correct.mean()), "accepted":int(accepted.sum()),
                        "accepted_top1":float(correct[accepted].mean()),
                        "by_label_top1":{label:round(float(correct[np.array(expected)==i].mean()),4)
                                         for i,label in enumerate(ALPHABET)}}
    (ASSET_DIR / "evaluation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print({key:{k:v for k,v in report[key].items() if k!="by_label_top1"} for key in ("validation","heldout")})


if __name__ == "__main__":
    main()
