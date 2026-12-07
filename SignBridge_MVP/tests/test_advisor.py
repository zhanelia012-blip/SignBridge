import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from qt_fixture import dispose_window
from signbridge.advisor import AdvisorScreen
from signbridge.decision import (
    CHANNELS, DETAILED_MESSAGE, PRIORITIES, SHORT_REQUEST, assess_channels,
)


class AdvisorTest(unittest.TestCase):
    def test_context_switch_and_weighted_totals(self):
        for kind, priority, winner in (
            (SHORT_REQUEST, "Тез жауап беру", "picture"),
            (DETAILED_MESSAGE, "Тез жауап беру", "voice"),
            (DETAILED_MESSAGE, "Ойды үнсіз жеткізу", "text"),
        ):
            with self.subTest(kind=kind, priority=priority):
                rows = assess_channels(kind, priority, set(CHANNELS), {"camera", "microphone"})
                self.assertEqual(winner, rows[0].mode)
                self.assertAlmostEqual(1, sum(PRIORITIES[priority]))
                for row in rows:
                    expected = sum(value * weight for value, weight in zip(row.ratings, PRIORITIES[priority]))
                    self.assertAlmostEqual(expected, row.score)

    def test_filtered_channels_never_win_and_absence_is_explicit(self):
        priority = next(iter(PRIORITIES))
        rows = assess_channels(SHORT_REQUEST, priority, {"sign"}, {"camera"})
        self.assertEqual("sign", rows[0].mode)
        self.assertTrue(all(row.score is None for row in rows[1:]))
        rows = assess_channels(SHORT_REQUEST, priority, {"sign", "voice"}, set())
        self.assertTrue(all(row.score is None for row in rows))
        self.assertIn("Камера", next(row for row in rows if row.mode == "sign").reason)


class AdvisorScreenTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_controls_selection_navigation_and_reset(self):
        screen = AdvisorScreen()
        self.addCleanup(dispose_window, screen)
        seen = []
        screen.mode_requested.connect(seen.append)
        self.assertEqual(4, screen.table.rowCount())
        screen.open_button.click()
        self.assertEqual(["picture"], seen)
        screen.message_kind.setCurrentText(DETAILED_MESSAGE)
        screen.priority.setCurrentText("Тез жауап беру")
        screen.devices["microphone"].click()
        screen.open_button.click()
        self.assertEqual("voice", seen[-1])
        self.assertIn("0–10", screen.table.horizontalHeaderItem(4).text())
        self.assertEqual("10 → 6,50", screen.table.item(0, 2).text())
        text_row = next(i for i, entry in enumerate(screen.results) if entry.mode == "text")
        screen.table.setCurrentCell(text_row, 0)
        screen.open_button.click()
        self.assertEqual("text", seen[-1])
        for check in screen.abilities.values():
            check.setChecked(False)
        self.assertFalse(screen.open_button.isEnabled())
        self.assertIn("табылмады", screen.lead.text())
        screen.reset()
        self.assertEqual("picture", screen.results[0].mode)
        self.assertFalse(screen.devices["microphone"].isChecked())
