"""Detección, calidad y embeddings faciales con modelos de OpenCV Zoo (YuNet + SFace).

Los objetos de OpenCV no son seguros entre hilos: cada `FaceEngine` debe usarse desde un solo hilo, o
protegerse con su `lock`.
"""

import threading
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from vision.core.config import get_settings

DETECTOR_FILE = "face_detection_yunet_2023mar.onnx"
RECOGNIZER_FILE = "face_recognition_sface_2021dec.onnx"
MODEL_CODE = "sface-2021dec"
EMBED_DIM = 128


class ModelsMissing(RuntimeError):
    pass


@dataclass
class Face:
    box: tuple[float, float, float, float]  # x, y, w, h en píxeles
    score: float
    raw: np.ndarray  # fila de YuNet (caja + 5 puntos + puntuación)
    quality: float = 0.0

    @property
    def center(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2


def models_path() -> Path:
    p = Path(get_settings().models_dir)
    if not p.is_absolute():
        p = Path(__file__).resolve().parents[3] / p
    return p


class FaceEngine:
    def __init__(self, score_threshold: float = 0.75) -> None:
        base = models_path()
        det, rec = base / DETECTOR_FILE, base / RECOGNIZER_FILE
        if not det.exists() or not rec.exists():
            raise ModelsMissing(f"Faltan los modelos de visión en {base}. Ver docs/despliegue.md.")
        self.detector = cv2.FaceDetectorYN.create(str(det), "", (320, 320), score_threshold, 0.3, 50)
        self.recognizer = cv2.FaceRecognizerSF.create(str(rec), "")
        self.lock = threading.Lock()

    def detect(self, image: np.ndarray) -> list[Face]:
        h, w = image.shape[:2]
        self.detector.setInputSize((w, h))
        _, rows = self.detector.detect(image)
        faces: list[Face] = []
        if rows is None:
            return faces
        for r in rows:
            x, y, bw, bh = (float(v) for v in r[:4])
            face = Face((x, y, bw, bh), float(r[-1]), r)
            face.quality = quality(image, face)
            faces.append(face)
        return faces

    def embed(self, image: np.ndarray, face: Face) -> np.ndarray:
        aligned = self.recognizer.alignCrop(image, face.raw)
        vec = self.recognizer.feature(aligned).astype(np.float32).reshape(-1)
        n = np.linalg.norm(vec)
        return vec / n if n else vec


def quality(image: np.ndarray, face: Face) -> float:
    """Calidad 0..1: tamaño del rostro, nitidez (varianza del laplaciano) y confianza del detector."""
    x, y, w, h = face.box
    size = min(1.0, min(w, h) / 112.0)
    x0, y0 = max(0, int(x)), max(0, int(y))
    crop = image[y0 : y0 + max(1, int(h)), x0 : x0 + max(1, int(w))]
    if crop.size == 0:
        return 0.0
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    sharp = min(1.0, cv2.Laplacian(gray, cv2.CV_64F).var() / 250.0)
    return round(0.4 * size + 0.3 * sharp + 0.3 * face.score, 4)


def crop_jpeg(image: np.ndarray, face: Face, margin: float = 0.35) -> bytes:
    x, y, w, h = face.box
    H, W = image.shape[:2]
    mx, my = w * margin, h * margin
    x0, y0 = max(0, int(x - mx)), max(0, int(y - my))
    x1, y1 = min(W, int(x + w + mx)), min(H, int(y + h + my))
    ok, buf = cv2.imencode(".jpg", image[y0:y1, x0:x1], [cv2.IMWRITE_JPEG_QUALITY, 88])
    return buf.tobytes() if ok else b""


def decode_image(data: bytes, max_side: int = 1600) -> np.ndarray:
    """Decodifica (valida que sea imagen real) y limita el tamaño. Lanza ValueError si no es imagen."""
    arr = np.frombuffer(data, np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("El archivo no es una imagen JPEG o PNG válida.")
    h, w = img.shape[:2]
    scale = max_side / max(h, w)
    if scale < 1:
        img = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    return img


def encode_jpeg(img: np.ndarray, q: int = 90) -> bytes:
    """Re-codifica: descarta metadatos (EXIF, GPS) del archivo original."""
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    if not ok:
        raise ValueError("No se pudo codificar la imagen.")
    return buf.tobytes()


@dataclass
class Gallery:
    """Referencias faciales en memoria para comparación rápida (producto punto de vectores normalizados)."""

    person_ids: list[uuid.UUID] = field(default_factory=list)
    matrix: np.ndarray = field(default_factory=lambda: np.zeros((0, EMBED_DIM), np.float32))

    @classmethod
    def from_rows(cls, rows: list[tuple[uuid.UUID, bytes]]) -> "Gallery":
        if not rows:
            return cls()
        ids = [r[0] for r in rows]
        mat = np.vstack([np.frombuffer(r[1], np.float32) for r in rows])
        return cls(ids, mat)

    def best(self, emb: np.ndarray, k: int = 2) -> list[tuple[uuid.UUID, float]]:
        """Mejor similitud por persona, ordenadas de mayor a menor (las k primeras)."""
        if not self.person_ids:
            return []
        sims = self.matrix @ emb
        per: dict[uuid.UUID, float] = {}
        for pid, s in zip(self.person_ids, sims.tolist()):
            if s > per.get(pid, -2.0):
                per[pid] = s
        return sorted(per.items(), key=lambda kv: kv[1], reverse=True)[:k]


_shared: FaceEngine | None = None
_shared_lock = threading.Lock()


def shared_engine() -> FaceEngine:
    """Instancia para la API (procesamiento de fotos de referencia); usar con `engine.lock`."""
    global _shared
    with _shared_lock:
        if _shared is None:
            _shared = FaceEngine()
        return _shared
