from PySide6.QtCore import Qt


COLORS = {
    "canvas": "#E7EEEA",
    "surface": "#FCFBF7",
    "white": "#FFFFFF",
    "navy": "#173C39",
    "text": "#173633",
    "muted": "#4E6661",
    "primary": "#17665E",
    "primary_hover": "#0E504A",
    "border": "#C9D7D0",
    "soft": "#F0F4EF",
    "blue_soft": "#DEEFE8",
    "success": "#E9F8F1",
    "success_text": "#137A52",
    "danger": "#C93B4B",
}

METHOD_TINTS = {
    "sign": "#DFEEE7",
    "text": "#E5EDF5",
    "voice": "#F6E8D6",
    "picture": "#EEE7F1",
}


def app_stylesheet() -> str:
    c = COLORS
    return f"""
    * {{
        font-family: Inter, 'SF Pro Display', 'Segoe UI', sans-serif;
        color: {c['text']};
    }}
    QMainWindow, QWidget#root {{ background: {c['canvas']}; }}
    QWidget#surface {{ background: {c['surface']}; border-radius: 22px; }}
    QWidget#welcomeContent {{ background: {c['surface']}; }}
    QLabel {{ background: transparent; }}
    QLabel#eyebrow {{ color: {c['primary']}; font-size: 12px; font-weight: 600; }}
    QLabel#title {{ color: {c['text']}; font-size: 32px; font-weight: 700; }}
    QLabel#sectionTitle {{ color: {c['text']}; font-size: 24px; font-weight: 700; }}
    QLabel#body {{ color: {c['muted']}; font-size: 16px; }}
    QLabel#small {{ color: {c['muted']}; font-size: 14px; }}
    QPushButton {{
        background: {c['white']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        min-height: 48px;
        padding: 0 18px;
        font-size: 16px;
        font-weight: 600;
    }}
    QPushButton:hover {{ background: {c['soft']}; border-color: {c['primary']}; color: {c['primary']}; }}
    QPushButton:pressed {{ background: {c['blue_soft']}; }}
    QPushButton:focus {{ border: 2px solid {c['primary']}; }}
    QPushButton#primary {{ background: {c['primary']}; color: white; border: 1px solid {c['primary']}; }}
    QPushButton#primary:hover {{ background: {c['primary_hover']}; }}
    QPushButton#primary:focus {{ background: {c['primary_hover']}; border: 3px double white; }}
    QPushButton#primary:disabled {{ background: {c['soft']}; color: {c['muted']}; border: 1px solid {c['border']}; }}
    QPushButton#quiet {{ border: none; background: transparent; }}
    QPushButton#danger {{ color: {c['danger']}; border-color: #E9B8BF; }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {{
        background: {c['white']};
        border: 1px solid {c['border']};
        border-radius: 10px;
        min-height: 44px;
        padding: 0 12px;
        font-size: 16px;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border: 2px solid {c['primary']}; }}
    QTabWidget::pane {{ background: {c['white']}; border: 1px solid {c['border']}; border-radius: 10px; }}
    QTabBar::tab {{ background: {c['soft']}; color: {c['text']}; border: 1px solid {c['border']};
        padding: 9px 14px; font-weight: 600; font-size: 15px; }}
    QTabBar::tab:selected {{ background: {c['blue_soft']}; color: {c['primary_hover']};
        border-bottom: 3px solid {c['primary']}; }}
    QDialog#signGuide, QDialog#signCapture, QWidget#gestureComposer {{ background: {c['surface']}; }}
    QListWidget#signVocabulary, QComboBox#gestureLanguage QAbstractItemView, QDialog#signCapture QComboBox QAbstractItemView {{
        background: {c['white']}; color: {c['text']}; border: 1px solid {c['border']};
        selection-background-color: {c['blue_soft']}; selection-color: {c['text']}; font-size: 16px;
    }}
    QListWidget#signVocabulary::item {{ min-height: 25px; padding: 3px 6px; }}
    QListWidget#signVocabulary::item:selected {{ background: {c['blue_soft']}; color: {c['text']}; }}
    QTableWidget {{
        background: {c['white']};
        border: 1px solid {c['border']};
        border-radius: 16px;
        gridline-color: {c['soft']};
        selection-background-color: {c['blue_soft']};
        selection-color: {c['text']};
        font-size: 14px;
    }}
    QHeaderView::section {{ background: {c['soft']}; border: none; padding: 10px; color: {c['muted']}; font-weight: 600; }}
    QScrollArea {{ border: none; background: transparent; }}
    QProgressBar {{ background: {c['soft']}; border: none; border-radius: 6px; height: 10px; text-align: center; }}
    QProgressBar::chunk {{ background: {c['primary']}; border-radius: 6px; }}
    QCheckBox {{ font-size: 16px; spacing: 10px; }}
    QCheckBox::indicator {{ width: 20px; height: 20px; border: 1px solid {c['border']}; border-radius: 6px; background: white; }}
    QCheckBox::indicator:checked {{ background: {c['primary']}; border-color: {c['primary']}; }}
    QCheckBox:focus {{ color: {c['primary']}; }}
    """


def align_center(widget):
    widget.setAlignment(Qt.AlignCenter)
    return widget
