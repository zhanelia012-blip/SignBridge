"""Train and evaluate the 10-word KRSL model from the upstream repository's ZIP."""

import argparse
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from signbridge.ksl_words import WORDS, WORDS_DIR, sequence_features


def read_corpus(archive_path):
    features, labels, signers = [], [], []
    skipped = 0
    with ZipFile(archive_path) as archive:
        for name in sorted(archive.namelist()):
            if "/V2-videos-5signers-isolated-signs-out/Absolute/" not in name or not name.endswith(".txt"):
                continue
            path = Path(name)
            word = path.parent.name.removesuffix("q")
            signer = int(path.stem.split("-")[0].removeprefix("P"))
            values = np.fromstring(archive.read(name), sep=" ", dtype=np.float32)
            if values.size == 0 or values.size % 42:
                skipped += 1
                continue
            descriptor = sequence_features(values.reshape(-1, 21, 2))
            if descriptor is None:
                skipped += 1
                continue
            features.append(descriptor)
            labels.append(tuple(WORDS).index(word))
            signers.append(signer)
    return np.array(features), np.array(labels, dtype=np.int32), np.array(signers), skipped


def evaluate(model, x, y, threshold):
    votes = model.getVotes(x, 0)
    probs = votes[1:] / votes[1:].sum(axis=1, keepdims=True)
    best = probs.argmax(axis=1)
    accepted = probs.max(axis=1) >= threshold
    correct = votes[0, best] == y
    return {
        "clips": int(len(y)), "correct_top1": int(correct.sum()),
        "accepted": int(accepted.sum()), "correct_accepted": int((accepted & correct).sum()),
        "per_word_top1": {word: [int((correct & (y == i)).sum()), int((y == i).sum())]
                          for i, word in enumerate(WORDS.values())},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--output", type=Path, default=WORDS_DIR)
    args = parser.parse_args()
    x, y, signers, skipped = read_corpus(args.archive)
    cv2.setRNGSeed(142)
    cv2.setNumThreads(2)
    model = cv2.ml.RTrees_create()
    model.setMaxDepth(16)
    model.setMinSampleCount(3)
    model.setActiveVarCount(24)
    model.setTermCriteria((cv2.TERM_CRITERIA_MAX_ITER, 140, 0))
    train = signers <= 3
    model.train(x[train], cv2.ml.ROW_SAMPLE, y[train])
    # P4 selects the cutoff. P5 is untouched until the final evaluation.
    valid = signers == 4
    threshold = 0.65
    for cutoff in np.arange(0.4, 0.91, 0.05):
        result = evaluate(model, x[valid], y[valid], cutoff)
        if result["accepted"] >= 25 and result["correct_accepted"] / result["accepted"] >= 0.90:
            threshold = round(float(cutoff), 2)
            break
    metrics = {
        "training_clips_P1_P2_P3": int(train.sum()),
        "skipped_empty_malformed_or_too_short": skipped,
        "threshold": threshold,
        "validation_P4": evaluate(model, x[valid], y[valid], threshold),
        "held_out_P5": evaluate(model, x[signers == 5], y[signers == 5], threshold),
    }
    args.output.mkdir(parents=True, exist_ok=True)
    model.save(str(args.output / "questions.xml.gz"))
    (args.output / "evaluation.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "labels.tsv").write_text("".join(f"{i}\t{v}\n" for i, v in enumerate(WORDS.values())), encoding="utf-8")
    print(json.dumps(metrics, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
