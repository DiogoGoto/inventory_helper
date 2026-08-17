
"""
TickHistory Venue By Day (VBD) demo app UI
Recreated with PySide6 (Qt), forced to the "Fusion" style so every widget is
drawn by Qt itself rather than delegated to the native OS toolkit. That's
what gives you a pixel-identical look on macOS, Windows, and Linux -
unlike tkinter/PySimpleGUI, which lets macOS's Aqua renderer override a lot
of styling.

Install:
    pip install PySide6
Run:
    python vbd_app_qt.py
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette, QColor
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QHBoxLayout,
    QGridLayout,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QTextEdit,
    QDateEdit,
    QProgressBar,
    QStatusBar,
    QFrame,
    QSplitter,
    QAbstractItemView,
)
from PySide6.QtCore import QDate

# ---------------------------------------------------------------------------
# Sample data (replace with real API calls)
# ---------------------------------------------------------------------------
PACKAGES = [
    (16, "BAT - BATS Trading Inc"),
    (17, "BCO - BATSCHI-X Trade Reporting"),
    (18, "BDB - Beirut Stock Exchange"),
    (19, "BDS - BOAT - MIFID Aggregator Feed"),
    (20, "BEC - Chile Electronic Exchange, Santiago"),
    (21, "BER - Berlin Stock Exchange"),
    (22, "BFX - Brussels Futures and Options Exchange"),
    (23, "BIL - Bilbao Stock Exchange"),
    (24, "BLG - Bulgarian Stock Exchange"),
    (25, "BMF - Brazilian Commodities and Futures Exchange"),
    (26, "BOS - Boston Stock Exchange"),
    (27, "BRA - Bratislava Stock Exchange"),
    (28, "BRN - Berne Stock Exchange"),
    (29, "BRU - Brussels Stock Exchange"),
    (30, "BSE - BSE Ltd"),
]

DELIVERY_SCHEDULE = [
    (1, "BOS-2024-03-11-NORMALIZEDMP-Report-1-of-1.csv.gz", "Daily", "130", "2024-03-12"),
    (2, "BOS-2024-03-11-NORMALIZEDMP-Data-1-of-1.csv.gz", "Daily", "802,526", "2024-03-12"),
    (3, "BOS-2024-03-11-MARKETPRICE-Report-1-of-1.csv.gz", "Daily", "133", "2024-03-12"),
    (4, "BOS-2024-03-11-MARKETPRICE-Data-1-of-1.csv.gz", "Daily", "2,245,997", "2024-03-12"),
    (5, "BOS-2024-03-11-REF-Report-1-of-1.csv.gz", "Daily", "21", "2024-03-12"),
    (6, "BOS-2024-03-11-REF-Data-1-of-1.csv.gz", "Daily", "166", "2024-03-12"),
    (7, "BOS-2024-03-11-REF-Data-GICS-1-of-1.csv.gz", "Daily", "170", "2024-03-12"),
    (8, "BOS-2024-03-11-REF-Data-CUSIP-1-of-1.csv.gz", "Daily", "187", "2024-03-12"),
    (9, "BOS-2024-03-11-REF-Data-CUSIP-1-of-1.csv.gz", "Daily", "184", "2024-03-12"),
    (10, "BOS-2024-03-11-REF-Data-SEDOL-1-of-1.csv.gz", "Daily", "176", "2024-03-12"),
    (11, "BOS-2024-03-11-REF-Data-CUSIP-SEDOL-1-of-1.csv.gz", "Daily", "193", "2024-03-12"),
    (12, "BOS-2024-03-11-REF-Data-SEDOL-GICS-1-of-1.csv.gz", "Daily", "179", "2024-03-12"),
    (13, "BOS-2024-03-11-REF-Data-CUSIP-SEDOL-GICS-1-of-1.csv.gz", "Daily", "197", "2024-03-12"),
    (14, "BOS-2024-03-11-Instruments-CUSIP-SEDOL-1-of-1.csv.gz", "Daily", "207", "2024-03-12"),
    (15, "BOS-2024-03-11-Instruments-1-of-1.csv.gz", "Daily", "125", "2024-03-12"),
]

SAMPLE_DETAILS = """PackageDeliveryId:  0x0d9f8be3409a8b0
UserPackageId:      0x04f21a8d16559db1
SubscriptionId:     0x0400dc1d24a00cb4
Name:               BOS-2024-03-11-REF-Data-C
USIP-SEDOL-1-of-1.csv.gz
CreateDateTime:     2024-03-11T21:17:37.746Z
ReleaseDateTime:    2024-03-12T01:00:00.000Z
FileSizeBytes:      198057
Frequency:          Daily
ContentMd5:         9c7b5fb5498875573dc2f7585
391c3547"""


# ---------------------------------------------------------------------------
# Sidebar (left green nav column)
# ---------------------------------------------------------------------------
class Sidebar(QFrame):
    def __init__(self, refresh_cb, retrieve_cb):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(90)
        self.setStyleSheet(
            "#sidebar { background-color: #dcecd7; }"
            "#sidebar QLabel { color: #333333; }"
        )

        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignTop)
        layout.setContentsMargins(8, 12, 8, 12)
        layout.setSpacing(6)

        vbd_label = QLabel("VBD\nPackages")
        vbd_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(vbd_label)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(refresh_cb)
        layout.addWidget(refresh_btn)

        layout.addSpacing(24)

        ds_label = QLabel("Delivery\nSchedule")
        ds_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(ds_label)

        retrieve_btn = QPushButton("Retrieve")
        retrieve_btn.clicked.connect(retrieve_cb)
        layout.addWidget(retrieve_btn)

        layout.addStretch()


# ---------------------------------------------------------------------------
# Read-only detail row helper (UserPackageId / PackageId / etc.)
# ---------------------------------------------------------------------------
def make_detail_field():
    field = QLineEdit()
    field.setReadOnly(True)
    return field


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------
class VbdWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("TickHistory Venue By Day demo app")
        self.resize(720, 620)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)

        # --- Sidebar ---
        sidebar = Sidebar(self.on_refresh, self.on_retrieve)
        root_layout.addWidget(sidebar)

        # --- Right side content ---
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(8, 8, 8, 8)
        content_layout.setSpacing(8)
        root_layout.addWidget(content, stretch=1)

        # Package table
        self.package_table = QTableWidget(len(PACKAGES), 2)
        self.package_table.setHorizontalHeaderLabels(["#", "PackageName"])
        self.package_table.verticalHeader().setVisible(False)
        self.package_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.package_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.package_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.package_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for row, (num, name) in enumerate(PACKAGES):
            self.package_table.setItem(row, 0, QTableWidgetItem(str(num)))
            self.package_table.setItem(row, 1, QTableWidgetItem(name))
        self.package_table.setFixedHeight(240)
        self.package_table.itemSelectionChanged.connect(self.on_package_selected)
        content_layout.addWidget(self.package_table)

        # Detail fields grid
        detail_frame = QFrame()
        detail_grid = QGridLayout(detail_frame)
        detail_grid.setContentsMargins(4, 4, 4, 4)
        self.user_pkg_id = make_detail_field()
        self.pkg_id = make_detail_field()
        self.pkg_name = make_detail_field()
        self.sub_id = make_detail_field()
        for i, (label, field, value) in enumerate(
            [
                ("UserPackageId:", self.user_pkg_id, "0x04f21a8d16559db1"),
                ("PackageId:", self.pkg_id, "0x04f21a8d16559db1"),
                ("PackageName:", self.pkg_name, "BOS - Boston Stock Exchange"),
                ("SubscriptionId:", self.sub_id, "0x0400dc1d24a00cb4"),
            ]
        ):
            field.setText(value)
            detail_grid.addWidget(QLabel(label), i, 0)
            detail_grid.addWidget(field, i, 1)
        content_layout.addWidget(detail_frame)

        # Package date row
        date_row = QHBoxLayout()
        date_row.addWidget(QLabel("Package Date:"))
        self.pkg_date = QDateEdit()
        self.pkg_date.setCalendarPopup(True)
        self.pkg_date.setDisplayFormat("yyyy-MM-dd")
        self.pkg_date.setDate(QDate(2024, 3, 11))
        date_row.addWidget(self.pkg_date)
        date_row.addStretch()
        content_layout.addLayout(date_row)

        # Delivery schedule table + info panel (splitter, like the screenshot)
        splitter = QSplitter(Qt.Horizontal)

        self.schedule_table = QTableWidget(len(DELIVERY_SCHEDULE), 5)
        self.schedule_table.setHorizontalHeaderLabels(
            ["#", "Name", "Frequency", "Size (KB)", "Released Date"]
        )
        self.schedule_table.verticalHeader().setVisible(False)
        self.schedule_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.schedule_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.schedule_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.schedule_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        for row, (num, name, freq, size, released) in enumerate(DELIVERY_SCHEDULE):
            self.schedule_table.setItem(row, 0, QTableWidgetItem(str(num)))
            self.schedule_table.setItem(row, 1, QTableWidgetItem(name))
            self.schedule_table.setItem(row, 2, QTableWidgetItem(freq))
            self.schedule_table.setItem(row, 3, QTableWidgetItem(size))
            self.schedule_table.setItem(row, 4, QTableWidgetItem(released))
        self.schedule_table.itemSelectionChanged.connect(self.on_file_selected)
        splitter.addWidget(self.schedule_table)

        self.info_panel = QTextEdit()
        self.info_panel.setReadOnly(True)
        self.info_panel.setPlainText(SAMPLE_DETAILS)
        self.info_panel.setFontFamily("Courier New")
        splitter.addWidget(self.info_panel)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        content_layout.addWidget(splitter, stretch=1)

        # Download row
        download_row = QHBoxLayout()
        self.download_btn = QPushButton("Download")
        self.download_btn.clicked.connect(self.on_download)
        download_row.addWidget(self.download_btn)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        download_row.addWidget(self.progress, stretch=1)
        content_layout.addLayout(download_row)

        # Status bar
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("Ready")

    # -- Event handlers --------------------------------------------------
    def on_refresh(self):
        self.status_bar.showMessage("Package list refreshed.")

    def on_retrieve(self):
        self.status_bar.showMessage("Delivery schedule retrieved.")

    def on_package_selected(self):
        rows = self.package_table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        num, name = PACKAGES[row]
        self.pkg_name.setText(name)
        self.status_bar.showMessage(f"Selected package #{num}")

    def on_file_selected(self):
        rows = self.schedule_table.selectionModel().selectedRows()
        if not rows:
            return
        row = rows[0].row()
        _, name, _, size, _ = DELIVERY_SCHEDULE[row]
        self.info_panel.setPlainText(f"Selected file:\n{name}\nSize: {size} KB")

    def on_download(self):
        rows = self.schedule_table.selectionModel().selectedRows()
        if not rows:
            self.status_bar.showMessage("Select a file to download first.")
            return
        row = rows[0].row()
        _, name, _, _, _ = DELIVERY_SCHEDULE[row]
        self.progress.setValue(100)
        self.status_bar.showMessage(f'File "{name}" downloaded')


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    app = QApplication(sys.argv)

    # This is the key line for cross-platform consistency: "Fusion" is
    # drawn entirely by Qt, so macOS, Windows, and Linux all render every
    # widget (buttons, tables, scrollbars, progress bars...) identically,
    # instead of macOS substituting its native Aqua widgets.
    app.setStyle("Fusion")

    # Optional: a light, neutral palette so it doesn't pick up whatever
    # dark/light mode the OS happens to be in. Comment this out if you'd
    # rather it follow the system's light/dark setting.
    palette = QPalette()
    palette.setColor(QPalette.Window, QColor(240, 240, 240))
    palette.setColor(QPalette.Base, QColor(255, 255, 255))
    palette.setColor(QPalette.Text, QColor(0, 0, 0))
    palette.setColor(QPalette.Button, QColor(240, 240, 240))
    palette.setColor(QPalette.ButtonText, QColor(0, 0, 0))
    app.setPalette(palette)

    window = VbdWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()

