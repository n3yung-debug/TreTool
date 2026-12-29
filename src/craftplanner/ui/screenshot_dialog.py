"""Shows what was read from a screenshot. Nothing is used until the user confirms it."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..models import Rarity
from ..moddb import ModDb
from ..ocr import Draft, compose, make_draft

_HINT = (
    "Check every number against the picture: text recognition gets them wrong. One line per mod line. "
    "Add (rune), (implicit), (fractured), (crafted), (desecrated), (prefix) or (suffix) after a line where it applies."
)


class ScreenshotDialog(QDialog):
    def __init__(self, image: QImage, lines: list[str], db: ModDb, parent: QWidget | None = None):
        super().__init__(parent)
        self.setWindowTitle("Check what was read")
        self.resize(1000, 650)
        self._lines, self._db = lines, db

        picture = QLabel()
        pixmap = QPixmap.fromImage(image)
        picture.setPixmap(
            pixmap.scaledToWidth(560, Qt.TransformationMode.SmoothTransformation) if pixmap.width() > 560 else pixmap
        )
        scroll = QScrollArea()
        scroll.setWidget(picture)

        self.class_box = QComboBox()
        self.class_box.addItem("Choose the item type", None)
        for stem in db.classes:
            self.class_box.addItem(stem.replace("_", " "), stem)
        self.rarity_box = QComboBox()
        for rarity in (Rarity.RARE, Rarity.MAGIC, Rarity.NORMAL):
            self.rarity_box.addItem(rarity.value, rarity)
        self.name_edit, self.base_edit = QLineEdit(), QLineEdit()
        self.level_box = QSpinBox()
        self.level_box.setRange(0, 100)
        self.level_box.setSpecialValueText("not read")
        self.socket_box = QSpinBox()
        self.socket_box.setRange(0, 6)
        self.corrupted_box = QCheckBox("Corrupted")
        self.mods_edit = QPlainTextEdit()
        self.warning = QLabel()
        self.warning.setWordWrap(True)
        self.warning.setStyleSheet("color:#b36b00;")
        hint = QLabel(_HINT)
        hint.setWordWrap(True)

        form = QFormLayout()
        form.addRow("Item type", self.class_box)
        form.addRow("Rarity", self.rarity_box)
        form.addRow("Name", self.name_edit)
        form.addRow("Base", self.base_edit)
        form.addRow("Item level", self.level_box)
        form.addRow("Sockets", self.socket_box)
        form.addRow("", self.corrupted_box)
        self.buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = self.buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("It's correct, use it")
        self.ok.setAutoDefault(False)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        right = QVBoxLayout()
        right.addLayout(form)
        right.addWidget(hint)
        right.addWidget(self.mods_edit, 1)
        right.addWidget(self.warning)
        right.addWidget(self.buttons)
        layout = QHBoxLayout(self)
        layout.addWidget(scroll, 1)
        layout.addLayout(right, 1)

        self._fill(make_draft(lines, db))
        self.class_box.currentIndexChanged.connect(self._class_changed)
        self.level_box.valueChanged.connect(self._check)

    def _fill(self, draft: Draft) -> None:
        self.class_box.setCurrentIndex(max(0, self.class_box.findData(draft.data_class)))
        self.name_edit.setText(draft.name)
        self.base_edit.setText(draft.base)
        self.level_box.setValue(draft.item_level or 0)
        self.socket_box.setValue(draft.sockets)
        self.corrupted_box.setChecked(draft.corrupted)
        self.mods_edit.setPlainText("\n".join(draft.mods))
        self.unsure = draft.unsure
        self._check()

    def _class_changed(self) -> None:
        """Another type has other mods, so read the lines again with those."""
        draft = make_draft(self._lines, self._db, self.class_box.currentData())
        draft.item_level = self.level_box.value() or draft.item_level
        self._fill(draft)

    def _check(self) -> None:
        problems = []
        if self.class_box.currentData() is None:
            problems.append("Choose the item type.")
        if not self.level_box.value():
            problems.append("Enter the item level.")
        self.ok.setEnabled(not problems)
        if self.unsure:
            problems.append("Not recognised as mods, fix or delete: " + "; ".join(self.unsure))
        self.warning.setText("\n".join(problems))

    def item_text(self) -> str:
        return compose(
            Draft(
                data_class=self.class_box.currentData(),
                rarity=self.rarity_box.currentData(),
                name=self.name_edit.text().strip(),
                base=self.base_edit.text().strip(),
                item_level=self.level_box.value() or None,
                sockets=self.socket_box.value(),
                mods=self.mods_edit.toPlainText().splitlines(),
                corrupted=self.corrupted_box.isChecked(),
            )
        )
