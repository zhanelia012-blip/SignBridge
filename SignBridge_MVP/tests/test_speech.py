import unittest
import os
from enum import Enum
from struct import pack
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QObject, Signal
from PySide6.QtMultimedia import QAudioFormat
from PySide6.QtWidgets import QApplication

from qt_fixture import dispose_window
from signbridge.speech import SpeechInput

from signbridge.speech_engine import mono_pcm, suggested_name


class SpeechTests(unittest.TestCase):
    def test_name_from_kazakh_and_russian(self):
        self.assertEqual(suggested_name("менің атым айжан."), "Айжан")
        self.assertEqual(suggested_name("меня зовут александр иванов"), "Александр Иванов")
        self.assertEqual(suggested_name("Мен Айжанмын."), "Айжан")
        self.assertEqual(suggested_name("Менің есімім Әлия"), "Әлия")
        self.assertEqual(suggested_name("Әлия Нұр-Сұлтан"), "Әлия Нұр-Сұлтан")
        self.assertEqual(suggested_name("менің атым"), "")

    def test_native_microphone_formats(self):
        self.assertEqual(mono_pcm(pack("<hhhh", 10, 20, -10, -20), 2, "Int16"), pack("<hh", 15, -15))
        self.assertEqual(mono_pcm(pack("<ff", 1, -1), 1, "Float"), pack("<hh", 32767, -32768))
        self.assertEqual(mono_pcm(bytes((128, 64)), 1, "UInt8"), pack("<hh", 0, -16384))
        self.assertEqual(mono_pcm(pack("<ii", 65536, -65536), 1, "Int32"), pack("<hh", 1, -1))

    def test_native_audio_enum_start_levels_and_silent_device(self):
        # Qt 6.12's audio backend returns a different enum class from QAudio.Error.
        # A healthy device used to be stopped immediately after opening.
        class BackendError(Enum):
            NoError = 0

        class BackendState(Enum):
            IdleState = 1

        class Input:
            def preferredFormat(self):
                fmt = QAudioFormat()
                fmt.setChannelCount(2)
                fmt.setSampleRate(48000)
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Float)
                return fmt

            def id(self):
                return b"builtin"

            def description(self):
                return "Built-in microphone"

        class Devices(QObject):
            audioInputsChanged = Signal()

            def audioInputs(self):
                return [Input()]

            def defaultAudioInput(self):
                return Input()

        class Source(QObject):
            def __init__(self, device, fmt, parent):
                super().__init__(parent)
                self.fmt, self.chunk = fmt, b""

            def setBufferSize(self, _size): pass
            def format(self): return self.fmt
            def error(self): return BackendError.NoError
            def state(self): return BackendState.IdleState
            def start(self): return self
            def stop(self): pass

            def readAll(self):
                data, self.chunk = self.chunk, b""
                return data

        app = QApplication.instance() or QApplication([])
        with patch("signbridge.speech.QMediaDevices", Devices), patch("signbridge.speech.QAudioSource", Source):
            widget = SpeechInput(names=True)
            self.addCleanup(dispose_window, widget)
            widget.show()
            app.processEvents()
            widget._record()
            self.assertEqual(widget.button.text(), "Тоқтату және тану")
            self.assertTrue(widget.level.isVisible())
            self.assertFalse(widget.input_device.isEnabled())
            widget.source.chunk = pack("<ff", 0.1, 0.1) * 9600
            widget._collect()
            self.assertGreater(widget.level.value(), 0)
            with patch.object(widget.job, "start") as process:
                widget.finish_recording()
                process.assert_called_once()
                self.assertEqual(process.call_args.args[0], ["listen", "kk", "48000", "2", "Float"])
            self.assertIsNone(widget.source)
            widget.stop()
            widget._record()
            widget.source.chunk = bytes(9600 * 8)
            with patch.object(widget.job, "start") as process:
                widget.finish_recording()
                process.assert_not_called()
            self.assertIn("үнсіздік", widget.status.text())
            self.assertTrue(widget.input_device.isEnabled())
