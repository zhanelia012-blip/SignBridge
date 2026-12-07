import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from qt_fixture import dispose_window

from signbridge.gesture_keyboard import COLUMNS, KEYS, LETTERS, ROWS, GestureNameInput, pointed_key
from signbridge.gestures import GestureWorker, HandReading, PersonalSigns, PhraseSelection, StableSelection
from signbridge.gesture_teaching import GestureTeacher
from signbridge.camera import CameraPreview


class GestureTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_fast_phrase_changes_need_no_neutral_frame(self):
        phrases = PhraseSelection()
        sequence = (["A"] * 5 + ["B"] * 5 + ["A"] * 4 + [None] + ["A"] * 5
                    + [None] * 6 + ["A"] * 6)
        received = [result for frame, target in enumerate(sequence)
                    if (result := phrases.update(target, frame / 30)) is not None]
        self.assertEqual(received, ["A", "B", "A", "A"])

    def test_spikes_and_processing_stalls_do_not_insert_extra_words(self):
        phrases = PhraseSelection()
        self.assertIsNone(phrases.update("A", 0))
        self.assertIsNone(phrases.update("A", 1))
        self.assertIsNone(phrases.update("B", 1.04))
        self.assertIsNone(phrases.update("A", 1.08))
        self.assertIsNone(phrases.update("A", 1.12))
        self.assertEqual(phrases.update("A", 1.16), "A")
        for t in (2, 2.04, 2.08, 2.12):
            self.assertIsNone(phrases.update("A", t))
        slow = PhraseSelection(fast=False)
        self.assertFalse(any(slow.update("A", i / 30) for i in range(8)))
        self.assertIsNone(slow.update("A", .28))
        self.assertEqual(slow.update("A", .34), "A")

    def test_busy_worker_keeps_the_newest_camera_frame(self):
        worker = GestureWorker()
        for i in range(6):
            worker.submit(f"frame{i}", i)
        self.assertEqual(worker.frames.get_nowait(), ("frame5", 5))
        worker.stop()
        worker.submit("late", 6)
        self.assertTrue(worker.frames.empty())

    def test_personal_sign_accepts_similar_shapes_and_rejects_conflicts(self):
        signs = PersonalSigns()
        examples = [(0.18, 0.2), (0.21, 0.19), (0.20, 0.22)]
        signs.add("Су", examples)
        self.assertEqual(signs.match((0.20, 0.17)), "Су")
        self.assertIsNone(signs.match((0.60, 0.55)))
        with self.assertRaises(ValueError):
            signs.add("Кітап", examples)
        with self.assertRaises(ValueError):
            signs.add("Басқа", [(0.30, 0.8), (0.8, 0.05), (0.6, 0.3)])
        signs.clear()
        self.assertIsNone(signs.match(examples[0]))

    def test_teaching_rejects_stock_phrases_and_requires_new_presentations(self):
        preview = CameraPreview()
        self.addCleanup(dispose_window, preview)
        teacher = GestureTeacher(preview)
        self.addCleanup(dispose_window, teacher)
        teacher.start()
        teacher.word.setText("Су")
        teacher.timeout.start()

        def series(start, features, reserved=None):
            for index in range(9):
                teacher._reading(HandReading(None, 0.0, None, start + index * .10, features, reserved))

        series(1, (1.2, 0.4), "Thumb_Up")
        self.assertFalse(teacher.examples)
        for i in range(3):
            series(3 * i + 2, None)
            series(3 * i + 3, (1.2, 0.4))
            self.assertEqual(len(teacher.examples), i + 1)
            if i < 2:
                teacher.timeout.start()
                series(3 * i + 4, (1.2, 0.4))
                self.assertEqual(len(teacher.examples), i + 1)
        teacher._save()
        self.assertEqual(preview.personal.match((1.19, 0.42)), "Су")
        self.assertFalse(preview.teaching)

    def test_hold_and_release(self):
        stable = StableSelection()
        observed = []
        # One brief dropped frame must not cause a duplicate.
        for tick in range(30):
            sign = None if tick == 13 or 16 <= tick < 21 else "Thumb_Up"
            result = stable.update(sign, tick / 10)
            if result is not None:
                observed.append(result)
        self.assertEqual(observed, ["Thumb_Up", "Thumb_Up"])

    def test_no_selection_from_isolated_frames(self):
        stable = StableSelection()
        for timestamp in [0, 1, 2, 3]:
            self.assertIsNone(stable.update("Thumb_Up", timestamp))

    def test_letter_grid_covers_kazakh_alphabet(self):
        self.assertEqual(len(set(LETTERS)), 42)
        for i, key in enumerate(KEYS):
            x = .1 + .8 * (i % COLUMNS + .5) / COLUMNS
            y = .12 + .66 * (i // COLUMNS + .5) / ROWS
            self.assertEqual(pointed_key((x, y)), key)
        self.assertIsNone(pointed_key((0, 0)))
        self.assertIsNone(pointed_key(None))

    def test_spelling_accepts_a_name_using_camera_pointer_samples(self):
        keyboard = GestureNameInput()
        self.addCleanup(dispose_window, keyboard)
        changes, accepted = [], []
        keyboard.text_changed.connect(changes.append)
        keyboard.accepted.connect(accepted.append)
        tick = 1
        for key in ("Ә", "Л", "И", "Өшіру", "І", "Дайын"):
            i = KEYS.index(key)
            point = (.1 + .8 * (i % COLUMNS + .5) / COLUMNS, .12 + .66 * (i // COLUMNS + .5) / ROWS)
            for _ in range(12):
                keyboard.camera_preview.pointer_read.emit(point, tick / 10)
                tick += 1
        self.assertEqual(changes, ["Ә", "Әл", "Әли", "Әл", "Әлі"])
        self.assertEqual(accepted, ["Әлі"])
