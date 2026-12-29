"""Ask tab: crafting questions, answered from the bundled data."""

from collections.abc import Callable
from html import escape

from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from ..ask import NO, UNSURE, YES, Answer, Asker
from ..moddb import ModDb
from ..models import Item

EXAMPLES = (
    "Can I use an omen of sinistral crystallisation with an essence of the abyss?",
    "What does Omen of Whittling do?",
    "Best movement speed on boots",
    "Can I use an Exalted Orb on my item?",
)
_COLOURS = {YES: "#6fcf7f", NO: "#ff7b72", UNSURE: "#ffc266"}


def answer_html(question: str, answer: Answer) -> str:
    verdict = ""
    if answer.verdict:
        verdict = f'<span style="color:{_COLOURS[answer.verdict]}"><b>{answer.verdict}.</b></span> '
    points = "".join(f"<li>{escape(p).replace(chr(10), '<br>')}</li>" for p in answer.points)
    sources = f'<p style="color:#888888">From {escape(", ".join(answer.sources))}.</p>' if answer.sources else ""
    return (
        f'<p style="color:#9aa4b2">{escape(question)}</p><p>{verdict}<b>{escape(answer.headline)}</b></p>'
        f"<ul>{points}</ul>{sources}"
    )


class AskView(QWidget):
    def __init__(self, db: ModDb, item: Callable[[], Item | None]):
        super().__init__()
        self.asker = Asker(db)
        self._item = item
        self._history: list[str] = []
        self.box = QLineEdit()
        self.box.setPlaceholderText("Ask about an omen, essence, orb, bone or mod…")
        self.box.returnPressed.connect(self.ask)
        button = QPushButton("Ask")
        button.clicked.connect(self.ask)
        row = QHBoxLayout()
        row.addWidget(self.box, 1)
        row.addWidget(button)
        self.output = QTextBrowser()
        self.output.setStyleSheet("background:#1b1b1f; color:#dddddd; font-size:13px;")
        self.output.setOpenLinks(False)
        self.output.anchorClicked.connect(lambda url: self.ask_text(EXAMPLES[int(url.path())]))
        links = "".join(f'<li><a style="color:#7fb2ff" href="{i}">{escape(q)}</a></li>' for i, q in enumerate(EXAMPLES))
        self.output.setHtml(f"<p>Try one of these:</p><ul>{links}</ul>")
        note = QLabel(
            "Answers come from the bundled poe2db data and your crafting rules, not from an AI or the internet. "
            "It uses the item on the Item tab when that helps."
        )
        note.setWordWrap(True)
        layout = QVBoxLayout(self)
        layout.addLayout(row)
        layout.addWidget(self.output, 1)
        layout.addWidget(note)

    def ask(self) -> None:
        if text := self.box.text().strip():
            self.ask_text(text)
            self.box.clear()

    def ask_text(self, question: str) -> None:
        answer = self.asker.ask(question, self._item())
        self._history = [answer_html(question, answer), *self._history[:19]]
        self.output.setHtml("<hr>".join(self._history))
