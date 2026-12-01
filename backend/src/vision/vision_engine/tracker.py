"""Seguimiento de rostros entre fotogramas, votación de identidad y cruce de línea virtual.

Un movimiento solo se genera cuando un seguimiento termina en el lado opuesto de la línea al que empezó:
acercarse y retirarse no es un cruce (docs/01-arquitectura.md §1.4).
"""

import itertools
import uuid
from dataclasses import dataclass, field

import numpy as np

_ids = itertools.count(1)


def iou(a: tuple, b: tuple) -> float:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    x0, y0 = max(ax, bx), max(ay, by)
    x1, y1 = min(ax + aw, bx + bw), min(ay + ah, by + bh)
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    union = aw * ah + bw * bh - inter
    return inter / union if union > 0 else 0.0


@dataclass
class Line:
    a: tuple[float, float]
    b: tuple[float, float]
    entry: str  # "left" | "right" respecto del sentido a→b, en coordenadas de imagen (y hacia abajo)

    def side(self, p: tuple[float, float]) -> int:
        (ax, ay), (bx, by) = self.a, self.b
        c = (bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)
        if abs(c) < 1e-4:
            return 0
        return 1 if c > 0 else -1  # +1 = derecha, -1 = izquierda

    @property
    def entry_sign(self) -> int:
        return 1 if self.entry == "right" else -1


@dataclass
class Vote:
    person_id: uuid.UUID | None
    similarity: float
    second: float  # segunda mejor similitud (otra persona), para medir ambigüedad


@dataclass
class Track:
    box: tuple
    first_t: float
    last_t: float
    ref: str = field(default_factory=lambda: f"t{next(_ids)}-{uuid.uuid4().hex[:6]}")
    frames: int = 1
    start_side: int = 0
    current_side: int = 0
    emitted_side: int = 0  # lado en el que ya se emitió un movimiento
    votes: list[Vote] = field(default_factory=list)
    sample_tick: int = 0
    best_quality: float = 0.0
    best_crop: bytes = b""
    label: str = ""
    color: tuple = (200, 200, 200)

    def wants_sample(self, max_samples: int) -> bool:
        """Muestrea cada fotograma hasta llenar la ventana; después, uno de cada tres (ventana móvil),
        para que la identidad se actualice si la persona sigue en cuadro o cambia la galería."""
        self.sample_tick += 1
        return len(self.votes) < max_samples or self.sample_tick % 3 == 0

    def add_vote(self, vote: "Vote", max_samples: int) -> None:
        self.votes.append(vote)
        if len(self.votes) > max_samples:
            del self.votes[0]


class Tracker:
    def __init__(self, line: Line, lost_after: float = 1.5, iou_min: float = 0.25) -> None:
        self.line = line
        self.lost_after = lost_after
        self.iou_min = iou_min
        self.tracks: list[Track] = []

    def update(self, boxes: list[tuple], t: float, size: tuple[int, int]) -> tuple[list[tuple[Track, int]], list[Track]]:
        """Asocia detecciones a seguimientos. Devuelve ([(track, índice_detección)], seguimientos_terminados)."""
        w, h = size
        pairs = sorted(
            ((iou(tr.box, bx), ti, di) for ti, tr in enumerate(self.tracks) for di, bx in enumerate(boxes)),
            reverse=True,
        )
        used_t, used_d, matched = set(), set(), []
        for score, ti, di in pairs:
            if score < self.iou_min or ti in used_t or di in used_d:
                continue
            used_t.add(ti)
            used_d.add(di)
            tr = self.tracks[ti]
            tr.box, tr.last_t, tr.frames = boxes[di], t, tr.frames + 1
            matched.append((tr, di))
        for di, bx in enumerate(boxes):
            if di not in used_d:
                tr = Track(box=bx, first_t=t, last_t=t)
                self.tracks.append(tr)
                matched.append((tr, di))
        for tr, _ in matched:
            x, y, bw, bh = tr.box
            s = self.line.side(((x + bw / 2) / w, (y + bh) / h))  # se usa la base del rostro
            if s:
                if tr.start_side == 0:
                    tr.start_side = s
                tr.current_side = s
        ended = [tr for tr in self.tracks if t - tr.last_t > self.lost_after]
        self.tracks = [tr for tr in self.tracks if t - tr.last_t <= self.lost_after]
        return matched, ended

    def crossing(self, tr: Track) -> str | None:
        """'in' / 'out' si el seguimiento cruzó la línea y aún no se emitió para ese lado."""
        if not tr.start_side or not tr.current_side or tr.current_side == tr.start_side:
            return None
        if tr.emitted_side == tr.current_side:
            return None
        return "in" if tr.current_side == self.line.entry_sign else "out"


@dataclass
class Identity:
    result: str  # identified | uncertain | unknown
    person_id: uuid.UUID | None
    similarity: float | None


def decide(votes: list[Vote], identify: float, uncertain: float, margin: float = 0.05) -> Identity:
    """Combina las comparaciones de varios fotogramas (no se decide con una sola imagen)."""
    if not votes:
        return Identity("uncertain", None, None)
    by_person: dict[uuid.UUID, list[Vote]] = {}
    for v in votes:
        if v.person_id is not None:
            by_person.setdefault(v.person_id, []).append(v)
    if not by_person:
        return Identity("unknown", None, max(v.similarity for v in votes))
    pid, pv = max(by_person.items(), key=lambda kv: (len(kv[1]), np.mean([v.similarity for v in kv[1]])))
    mean = float(np.mean([v.similarity for v in pv]))
    share = len(pv) / len(votes)
    gap = float(np.mean([v.similarity - v.second for v in pv]))
    if mean >= identify and share >= 0.5 and gap >= margin:
        return Identity("identified", pid, round(mean, 4))
    if mean >= uncertain:
        return Identity("uncertain", pid, round(mean, 4))
    return Identity("unknown", None, round(mean, 4))
