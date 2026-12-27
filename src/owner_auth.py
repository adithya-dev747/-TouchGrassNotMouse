"""Local owner-only face authentication, liveness check, and hand-to-owner binding.

100% offline: stores only compact numerical feature vectors in data/owner_profile.npz.
No raw images are saved or uploaded.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Tuple

import cv2
import numpy as np

from .config import Config, DEFAULT_OWNER_PROFILE_PATH

_GEO_ANCHORS = [
    33, 133, 362, 263,  # inner/outer eye corners
    1, 6, 168, 197,     # nose tip & bridge
    61, 291, 13, 14,    # mouth corners & center
    234, 454,           # left/right cheekbones
    152, 10,            # chin & forehead
    70, 300,            # outer eyebrows
]

_LEFT_EYE_EAR = (33, 160, 158, 133, 153, 144)
_RIGHT_EYE_EAR = (362, 385, 387, 263, 373, 380)


@dataclass
class FaceBox:
    """Normalized [0, 1] bounding box and identity score for a detected face."""

    x1: float
    y1: float
    x2: float
    y2: float
    cx: float
    cy: float
    width: float
    height: float
    similarity: float = 0.0
    is_owner: bool = False


class OwnerAuthenticator:
    """Verifies that only the enrolled laptop owner can control AirControl."""

    def __init__(
        self,
        config: Config,
        profile_path: Path = DEFAULT_OWNER_PROFILE_PATH,
    ) -> None:
        self.config = config
        self.profile_path = profile_path
        self._geo_template: Optional[np.ndarray] = None
        self._patch_template: Optional[np.ndarray] = None

        self._owner_box: Optional[FaceBox] = None
        self._other_faces: List[FaceBox] = []
        self._last_verify_ts: float = 0.0
        self._last_owner_seen_ts: float = 0.0
        self._liveness_passed: bool = False
        self._pin_unlocked: bool = False
        self._ear_min_seen: float = 1.0
        self._ear_max_seen: float = 0.0
        self._nose_x_history: List[float] = []

        self.load_profile()

    @property
    def is_enrolled(self) -> bool:
        return self._geo_template is not None and self._patch_template is not None

    @property
    def owner_box(self) -> Optional[FaceBox]:
        return self._owner_box

    @property
    def liveness_passed(self) -> bool:
        return self._liveness_passed

    def load_profile(self) -> bool:
        if not self.profile_path.exists():
            self._geo_template = None
            self._patch_template = None
            return False
        data = np.load(self.profile_path)
        self._geo_template = data["geo"].astype(np.float32)
        self._patch_template = data["patch"].astype(np.float32)
        return True

    def save_profile(self, geo_samples: List[np.ndarray], patch_samples: List[np.ndarray]) -> None:
        self.profile_path.parent.mkdir(parents=True, exist_ok=True)
        geo_mean = np.mean(np.stack(geo_samples, axis=0), axis=0).astype(np.float32)
        geo_mean /= max(float(np.linalg.norm(geo_mean)), 1e-6)

        patch_mean = np.mean(np.stack(patch_samples, axis=0), axis=0).astype(np.float32)
        patch_mean /= max(float(np.linalg.norm(patch_mean)), 1e-6)

        np.savez(self.profile_path, geo=geo_mean, patch=patch_mean)
        self._geo_template = geo_mean
        self._patch_template = patch_mean

    def reset_session(self) -> None:
        self._owner_box = None
        self._other_faces = []
        self._liveness_passed = not self.config.owner_liveness_required
        self._pin_unlocked = False
        self._ear_min_seen = 1.0
        self._ear_max_seen = 0.0
        self._nose_x_history.clear()

    def authorize_by_pin(self, multi_face_landmarks, now: float) -> None:
        """Unlock session via secret finger PIN and bind foreground face as owner for this session."""
        self._pin_unlocked = True
        self._liveness_passed = True
        self._last_owner_seen_ts = now
        self._last_verify_ts = now
        if multi_face_landmarks:
            boxes = [self._extract_face_box(fl) for fl in multi_face_landmarks]
            # Pick the largest (closest foreground) face as the owner
            best_idx = max(range(len(boxes)), key=lambda i: boxes[i].width * boxes[i].height)
            best_box = boxes[best_idx]
            best_box.is_owner = True
            best_box.similarity = 1.0
            self._owner_box = best_box
            self._other_faces = [b for i, b in enumerate(boxes) if i != best_idx]

    @staticmethod
    def _extract_geo_vector(face_landmarks) -> np.ndarray:
        pts = np.array(
            [[face_landmarks.landmark[i].x, face_landmarks.landmark[i].y] for i in _GEO_ANCHORS],
            dtype=np.float32,
        )
        eye_dist = float(np.linalg.norm(pts[0] - pts[3]))
        scale = max(eye_dist, 1e-4)

        diffs = pts[:, None, :] - pts[None, :, :]
        dists = np.linalg.norm(diffs, axis=-1) / scale
        tri_idx = np.triu_indices(len(_GEO_ANCHORS), k=1)
        vec = dists[tri_idx].astype(np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / max(norm, 1e-6)

    @staticmethod
    def _extract_face_box(face_landmarks) -> FaceBox:
        xs = [lm.x for lm in face_landmarks.landmark]
        ys = [lm.y for lm in face_landmarks.landmark]
        x1, x2 = max(0.0, min(xs)), min(1.0, max(xs))
        y1, y2 = max(0.0, min(ys)), min(1.0, max(ys))
        w = max(x2 - x1, 1e-4)
        h = max(y2 - y1, 1e-4)
        return FaceBox(x1=x1, y1=y1, x2=x2, y2=y2, cx=(x1 + x2) * 0.5, cy=(y1 + y2) * 0.5, width=w, height=h)

    @staticmethod
    def _extract_patch_vector(frame_bgr: np.ndarray, box: FaceBox) -> Optional[np.ndarray]:
        h_img, w_img = frame_bgr.shape[:2]
        px1 = max(0, int(box.x1 * w_img))
        py1 = max(0, int(box.y1 * h_img))
        px2 = min(w_img, int(box.x2 * w_img))
        py2 = min(h_img, int(box.y2 * h_img))
        if px2 - px1 < 24 or py2 - py1 < 24:
            return None

        roi = frame_bgr[py1:py2, px1:px2]
        gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (48, 48), interpolation=cv2.INTER_AREA)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
        eq = clahe.apply(gray).astype(np.float32)

        vec = eq.flatten()
        vec -= float(np.mean(vec))
        norm = float(np.linalg.norm(vec))
        if norm < 1e-5:
            return None
        return vec / norm

    @staticmethod
    def _eye_aspect_ratio(face_landmarks, indices: Tuple[int, ...]) -> float:
        p = [face_landmarks.landmark[i] for i in indices]
        v1 = math.hypot(p[1].x - p[5].x, p[1].y - p[5].y)
        v2 = math.hypot(p[2].x - p[4].x, p[2].y - p[4].y)
        h = max(math.hypot(p[0].x - p[3].x, p[0].y - p[3].y), 1e-5)
        return (v1 + v2) / (2.0 * h)

    def _update_liveness(self, face_landmarks) -> None:
        if self._liveness_passed:
            return
        ear_l = self._eye_aspect_ratio(face_landmarks, _LEFT_EYE_EAR)
        ear_r = self._eye_aspect_ratio(face_landmarks, _RIGHT_EYE_EAR)
        ear = 0.5 * (ear_l + ear_r)
        self._ear_min_seen = min(self._ear_min_seen, ear)
        self._ear_max_seen = max(self._ear_max_seen, ear)

        nose_x = face_landmarks.landmark[1].x
        self._nose_x_history.append(nose_x)
        if len(self._nose_x_history) > 25:
            self._nose_x_history.pop(0)
        head_motion = (max(self._nose_x_history) - min(self._nose_x_history)) if self._nose_x_history else 0.0

        if (self._ear_max_seen - self._ear_min_seen) > 0.065 or head_motion > 0.018:
            self._liveness_passed = True

    def extract_features(
        self, frame_bgr: np.ndarray, face_landmarks
    ) -> Optional[Tuple[np.ndarray, np.ndarray, FaceBox]]:
        box = self._extract_face_box(face_landmarks)
        patch = self._extract_patch_vector(frame_bgr, box)
        if patch is None:
            return None
        geo = self._extract_geo_vector(face_landmarks)
        return geo, patch, box

    def score_face(self, geo: np.ndarray, patch: np.ndarray) -> float:
        if self._geo_template is None or self._patch_template is None:
            return 0.0
        geo_sim = float(np.dot(geo, self._geo_template))
        patch_sim = float(np.dot(patch, self._patch_template))
        # Prioritize lighting-invariant 3D facial geometry (72%) + appearance (28%)
        return 0.72 * geo_sim + 0.28 * max(0.0, patch_sim)

    def update(
        self,
        frame_bgr: np.ndarray,
        multi_face_landmarks,
        now: float,
        force_verify: bool = False,
    ) -> bool:
        if not self.config.owner_lock_enabled:
            return True

        # If unlocked via secret finger PIN, stay unlocked while owner remains present
        if self._pin_unlocked:
            if not multi_face_landmarks:
                if (now - self._last_owner_seen_ts) > self.config.owner_absent_lock_sec:
                    self.reset_session()
                    return False
                return True
            boxes = [self._extract_face_box(fl) for fl in multi_face_landmarks]
            if self._owner_box is not None:
                best_idx = min(
                    range(len(boxes)),
                    key=lambda i: math.hypot(boxes[i].cx - self._owner_box.cx, boxes[i].cy - self._owner_box.cy),
                )
            else:
                best_idx = max(range(len(boxes)), key=lambda i: boxes[i].width * boxes[i].height)
            best_box = boxes[best_idx]
            best_box.is_owner = True
            best_box.similarity = 1.0
            self._owner_box = best_box
            self._other_faces = [b for i, b in enumerate(boxes) if i != best_idx]
            self._last_owner_seen_ts = now
            return True

        if not self.is_enrolled:
            return False

        if not multi_face_landmarks:
            if (now - self._last_owner_seen_ts) > self.config.owner_absent_lock_sec:
                self.reset_session()
                return False
            return self._owner_box is not None and self._liveness_passed

        should_verify = (
            force_verify
            or self._owner_box is None
            or not self._liveness_passed
            or (now - self._last_verify_ts) >= self.config.owner_verify_interval_sec
        )

        if not should_verify:
            boxes = [self._extract_face_box(fl) for fl in multi_face_landmarks]
            best_idx = min(
                range(len(boxes)),
                key=lambda i: math.hypot(boxes[i].cx - self._owner_box.cx, boxes[i].cy - self._owner_box.cy),
            )
            best_box = boxes[best_idx]
            if math.hypot(best_box.cx - self._owner_box.cx, best_box.cy - self._owner_box.cy) < 0.18:
                best_box.is_owner = True
                best_box.similarity = self._owner_box.similarity
                self._owner_box = best_box
                self._other_faces = [b for i, b in enumerate(boxes) if i != best_idx]
                self._last_owner_seen_ts = now
                return True
            should_verify = True

        if should_verify:
            self._last_verify_ts = now
            best_score = -1.0
            best_box: Optional[FaceBox] = None
            best_landmarks = None
            all_boxes: List[FaceBox] = []

            for fl in multi_face_landmarks:
                feats = self.extract_features(frame_bgr, fl)
                if feats is None:
                    continue
                geo, patch, box = feats
                sim = self.score_face(geo, patch)
                box.similarity = sim
                all_boxes.append(box)
                if sim > best_score:
                    best_score = sim
                    best_box = box
                    best_landmarks = fl

            if best_box is not None and best_score >= self.config.owner_similarity_threshold:
                best_box.is_owner = True
                self._owner_box = best_box
                self._other_faces = [b for b in all_boxes if b is not best_box]
                self._last_owner_seen_ts = now
                if best_landmarks is not None:
                    self._update_liveness(best_landmarks)
                return self._liveness_passed

            if (now - self._last_owner_seen_ts) > self.config.owner_absent_lock_sec:
                self.reset_session()
                return False

        return self._owner_box is not None and self._liveness_passed

    def select_owner_hands(self, multi_hand_landmarks) -> List[object]:
        """Return up to 2 hands spatially bound to the verified owner, sorted closest first."""
        if not multi_hand_landmarks:
            return []
        if not self.config.owner_lock_enabled or self._owner_box is None:
            return list(multi_hand_landmarks[:2])

        owner = self._owner_box
        margin = self.config.owner_hand_bind_margin

        zone_half_w = max(owner.width * (2.0 + margin), 0.34)
        zone_x1 = owner.cx - zone_half_w
        zone_x2 = owner.cx + zone_half_w
        zone_y1 = owner.y1 - owner.height * 0.45
        zone_y2 = 1.05

        candidates = []
        for hand in multi_hand_landmarks:
            wrist = hand.landmark[0]
            mcp = hand.landmark[9]
            hx = 0.5 * (wrist.x + mcp.x)
            hy = 0.5 * (wrist.y + mcp.y)

            if not (zone_x1 <= hx <= zone_x2 and zone_y1 <= hy <= zone_y2):
                continue

            dist_owner = math.hypot(hx - owner.cx, (hy - owner.cy) * 0.6)

            belongs_to_other = False
            for other in self._other_faces:
                dist_other = math.hypot(hx - other.cx, (hy - other.cy) * 0.6)
                if dist_other < dist_owner * 0.85:
                    belongs_to_other = True
                    break
            if belongs_to_other:
                continue

            candidates.append((dist_owner, hand))

        candidates.sort(key=lambda item: item[0])
        return [h for _, h in candidates[:2]]

    def select_owner_hand(self, multi_hand_landmarks) -> Optional[object]:
        hands = self.select_owner_hands(multi_hand_landmarks)
        return hands[0] if hands else None


def run_enrollment(config: Config, profile_path: Path = DEFAULT_OWNER_PROFILE_PATH) -> bool:
    """Interactive 5-second local owner face enrollment."""
    import mediapipe as mp

    auth = OwnerAuthenticator(config, profile_path)
    cap = cv2.VideoCapture(config.camera_index, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(config.camera_index)
    if not cap.isOpened():
        print("[AirControl] ERROR: Could not open webcam for enrollment.")
        return False

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, config.camera_width)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, config.camera_height)

    face_mesh = mp.solutions.face_mesh.FaceMesh(
        max_num_faces=1,
        refine_landmarks=False,
        min_detection_confidence=0.6,
        min_tracking_confidence=0.6,
    )

    geo_samples: List[np.ndarray] = []
    patch_samples: List[np.ndarray] = []
    target_samples = 45
    print("[AirControl] Enrollment started: Look at the camera and move slightly. Press Q to cancel.")

    try:
        while len(geo_samples) < target_samples:
            ok, frame = cap.read()
            if not ok:
                continue
            frame = cv2.flip(frame, 1)
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = face_mesh.process(rgb)

            status = "Position your face in view..."
            if res.multi_face_landmarks:
                fl = res.multi_face_landmarks[0]
                feats = auth.extract_features(frame, fl)
                if feats is not None:
                    geo, patch, box = feats
                    geo_samples.append(geo)
                    patch_samples.append(patch)
                    h, w = frame.shape[:2]
                    cv2.rectangle(
                        frame,
                        (int(box.x1 * w), int(box.y1 * h)),
                        (int(box.x2 * w), int(box.y2 * h)),
                        (0, 220, 120),
                        2,
                    )
                    pct = int(len(geo_samples) / target_samples * 100)
                    status = f"Enrolling Owner... {pct}% (turn head slightly & blink)"

            cv2.putText(frame, status, (16, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
            cv2.imshow("AirControl — Owner Enrollment", frame)
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                print("[AirControl] Enrollment cancelled.")
                return False

        auth.save_profile(geo_samples, patch_samples)
        print(f"[AirControl] Owner enrolled successfully -> {profile_path}")
        return True
    finally:
        face_mesh.close()
        cap.release()
        cv2.destroyAllWindows()
