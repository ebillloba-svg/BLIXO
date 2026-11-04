"""Blixo's look: a calm light theme on top of Qt's Fusion style.

Neutral grey panels, white work areas, one blue accent, roomier rows and
tabs, and flat tool buttons. Colours are kept in one place so the panels,
sheet tabs and docks match.
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QPalette

ACCENT = "#2563c9"
ACCENT_SOFT = "#dbe7fb"
PANEL = "#f2f4f7"
LINE = "#d5dae2"
TEXT = "#1f2937"
MUTED = "#5b6574"

QSS = f"""
QMainWindow, QDialog {{ background: {PANEL}; }}
QToolBar {{ background: {PANEL}; border: none; border-bottom: 1px solid {LINE}; padding: 3px 4px; spacing: 2px; }}
QToolBar::separator {{ background: {LINE}; width: 1px; margin: 4px 6px; }}
QToolButton {{ border: 1px solid transparent; border-radius: 4px; padding: 3px; }}
QToolButton:hover {{ background: #e6ebf2; border-color: {LINE}; }}
QToolButton:checked, QToolButton:pressed {{ background: {ACCENT_SOFT}; border-color: #9dbcf0; }}

QMenuBar {{ background: {PANEL}; border-bottom: 1px solid {LINE}; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: #e3e8ef; border-radius: 3px; }}
QMenu {{ background: white; border: 1px solid {LINE}; padding: 4px 0; }}
QMenu::item {{ padding: 5px 26px 5px 26px; }}
QMenu::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QMenu::separator {{ height: 1px; background: {LINE}; margin: 4px 8px; }}

QDockWidget {{ color: {TEXT}; titlebar-close-icon: none; }}
QDockWidget::title {{ background: #e7ebf1; padding: 5px 8px; border-bottom: 1px solid {LINE};
                      font-weight: 600; text-align: left; }}

QTabWidget::pane {{ border: 1px solid {LINE}; border-top: none; background: white; }}
QTabBar::tab {{ background: #e6eaf0; color: {MUTED}; border: 1px solid {LINE}; padding: 5px 12px;
               margin-right: 2px; border-top-left-radius: 4px; border-top-right-radius: 4px; }}
QTabBar::tab:selected {{ background: white; color: {TEXT}; border-bottom-color: white; }}
QTabBar::tab:hover:!selected {{ background: #eef2f7; color: {TEXT}; }}
QTabBar[sheetTabs="true"]::tab {{ border-radius: 0; border-bottom-left-radius: 4px; border-bottom-right-radius: 4px;
               border-top-color: {LINE}; padding: 5px 16px; }}
QTabBar[sheetTabs="true"]::tab:selected {{ border-top: 2px solid {ACCENT}; color: {TEXT}; font-weight: 600; }}

QTreeView, QTreeWidget, QListView, QListWidget, QTableView, QTableWidget {{
    background: white; alternate-background-color: #f8f9fb; border: 1px solid {LINE};
    selection-background-color: {ACCENT_SOFT}; selection-color: {TEXT}; outline: 0; }}
QTreeView::item, QListView::item {{ padding: 2px 2px; min-height: 20px; }}
QTreeView::item:hover, QListView::item:hover {{ background: #f0f4fa; }}
QTreeView::item:selected, QListView::item:selected {{ background: {ACCENT_SOFT}; color: {TEXT}; }}
QHeaderView::section {{ background: #eef1f5; color: {MUTED}; border: none; border-right: 1px solid {LINE};
                        border-bottom: 1px solid {LINE}; padding: 4px 6px; font-weight: 600; }}

QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ background: white; border: 1px solid #c3cad5; border-radius: 4px;
    padding: 3px 6px; selection-background-color: {ACCENT}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QPushButton {{ background: white; border: 1px solid #c3cad5; border-radius: 4px; padding: 5px 14px; }}
QPushButton:hover {{ background: #f3f6fa; border-color: #a9b3c1; }}
QPushButton:pressed, QPushButton:checked {{ background: {ACCENT_SOFT}; border-color: #9dbcf0; }}
QPushButton:default {{ border-color: {ACCENT}; }}
QGroupBox {{ border: 1px solid {LINE}; border-radius: 6px; margin-top: 14px; padding-top: 6px; background: white; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {MUTED}; font-weight: 600; }}
QProgressBar {{ border: 1px solid #c3cad5; border-radius: 4px; background: white; text-align: center; height: 16px; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QStatusBar {{ background: {PANEL}; border-top: 1px solid {LINE}; color: {MUTED}; }}
QStatusBar QLabel {{ color: {MUTED}; }}
QSplitter::handle {{ background: {LINE}; }}
QScrollBar:vertical {{ background: transparent; width: 11px; margin: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 11px; margin: 0; }}
QScrollBar::handle {{ background: #c4cbd6; border-radius: 4px; min-height: 24px; min-width: 24px; margin: 2px; }}
QScrollBar::handle:hover {{ background: #a7b1bf; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QToolTip {{ background: #1f2937; color: white; border: none; padding: 4px 6px; }}
"""


def apply_theme(app) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in ((QPalette.Window, PANEL), (QPalette.Base, "#ffffff"), (QPalette.AlternateBase, "#f8f9fb"),
                      (QPalette.Button, "#ffffff"), (QPalette.Text, TEXT), (QPalette.WindowText, TEXT),
                      (QPalette.ButtonText, TEXT), (QPalette.Highlight, ACCENT), (QPalette.HighlightedText, "#ffffff"),
                      (QPalette.ToolTipBase, "#1f2937"), (QPalette.ToolTipText, "#ffffff"),
                      (QPalette.PlaceholderText, "#8a93a1"), (QPalette.Mid, LINE)):
        pal.setColor(role, QColor(col))
    app.setPalette(pal)
    f = QFont(app.font())
    f.setFamilies(["Segoe UI", "Inter", "Helvetica Neue", "Arial", f.family()])
    if f.pointSizeF() < 9:
        f.setPointSizeF(9)
    app.setFont(f)
    app.setStyleSheet(QSS)
