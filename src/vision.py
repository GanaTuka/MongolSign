from pathlib import Path
from threading import Lock
import cv2
import numpy as np
import mediapipe as mp

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "wrist-scale-xyorder-v1"
DIM = 133


def features(hands):
    if len(hands) not in (1, 2):
        raise ValueError("Нэг эсвэл хоёр гар шаардлагатай.")
    sides = {"Left": -1, "Right": 1}
    slots, wrists, scales = [], [], []
    for h in sorted(hands, key=lambda h: h["points"][0][0]):
        p = np.asarray(h["points"], dtype=float)
        if p.shape != (21, 3) or not np.isfinite(p).all() or h["side"] not in sides:
            raise ValueError("Гарын цэгүүд дутуу байна.")
        rel = p - p[0]
        scale = np.linalg.norm(rel, axis=1).max()
        if scale < 1e-5:
            raise ValueError("Гарын хэмжээ тодорхойгүй.")
        slots.extend([1, sides[h["side"]], *(rel / scale).ravel()])
        wrists.append(p[0])
        scales.append(scale)
    if len(hands) == 1:
        slots.extend([0] * 65)
    # Image-landmark z is wrist-relative for each hand, so inter-hand depth is unavailable.
    delta = (wrists[-1] - wrists[0]) / np.mean(scales)
    return np.array([*slots, delta[0], delta[1], scales[-1] / scales[0]], dtype=float)


_lock = Lock()
_detector = None


def detect(jpeg):
    global _detector
    image = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    if image is None or max(image.shape[:2]) > 1920:
        raise ValueError("JPEG кадр буруу эсвэл хэт том.")
    # Mirror before detection to match MediaPipe selfie handedness convention.
    rgb = cv2.cvtColor(cv2.flip(image, 1), cv2.COLOR_BGR2RGB)
    vision = mp.tasks.vision
    with _lock:
        if _detector is None:
            options = vision.HandLandmarkerOptions(
                base_options=mp.tasks.BaseOptions(model_asset_path=str(ROOT/'assets/hand_landmarker.task')),
                num_hands=3)
            _detector = vision.HandLandmarker.create_from_options(options)
        result = _detector.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
    return [dict(points=[[p.x,p.y,p.z] for p in hand], side=side[0].category_name)
            for hand,side in zip(result.hand_landmarks,result.handedness)]
