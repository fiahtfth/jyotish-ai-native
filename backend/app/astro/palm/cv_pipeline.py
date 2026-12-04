# Vendored from https://github.com/yeonsumia/palmistry (Apache-2.0).
# Adapted from code/read_palm.py, rectification.py, detection.py,
# classification.py, measurement.py and tools.py: inference only,
# in-memory images (no file IO), deterministic measurements returned as data.
# MediaPipe landmark reference: https://google.github.io/mediapipe/solutions/hands.html
import base64
import io
import math

import cv2
import mediapipe as mp
import numpy as np
import torch
from PIL import Image, ImageDraw
from skimage.morphology import skeletonize

from .unet import UNet

RESIZE_VALUE = 256
MAX_IMAGE_DIM = 1024
_LINE_NAMES = ("heart", "head", "life")
_LINE_COLORS = {"heart": "red", "head": "green", "life": "blue"}

# MediaPipe hand-landmark targets after rectification (normalized, already
# horizontally flipped to match cv2.flip(image, 1)).
PTS_TARGET_NORMALIZED = np.float32(
    [[1 - 0.48203104734420776, 0.9063420295715332],
     [1 - 0.6043621301651001, 0.8119394183158875],
     [1 - 0.6763232946395874, 0.6790258884429932],
     [1 - 0.7340714335441589, 0.5716733932495117],
     [1 - 0.7896472215652466, 0.5098430514335632],
     [1 - 0.5655680298805237, 0.5117031931877136],
     [1 - 0.5979393720626831, 0.36575648188591003],
     [1 - 0.6135331392288208, 0.2713503837585449],
     [1 - 0.6196483373641968, 0.19251111149787903],
     [1 - 0.4928809702396393, 0.4982593059539795],
     [1 - 0.4899863600730896, 0.3213786780834198],
     [1 - 0.4894656836986542, 0.21283167600631714],
     [1 - 0.48334982991218567, 0.12900274991989136],
     [1 - 0.4258815348148346, 0.5180916786193848],
     [1 - 0.4033462107181549, 0.3581996262073517],
     [1 - 0.3938145041465759, 0.2616880536079407],
     [1 - 0.38608720898628235, 0.1775170862674713],
     [1 - 0.36368662118911743, 0.5642163157463074],
     [1 - 0.33553171157836914, 0.44737303256988525],
     [1 - 0.3209102153778076, 0.3749568462371826],
     [1 - 0.31213682889938354, 0.3026996850967407]])

# Pre-trained k-means centres for heart/head/life classification
# (from upstream get_cluster_centers, sorted by max_y).
CLUSTER_CENTERS = [
    np.array([5.232849, 4.881592, 6.3223267, 6.64093, 0.8113839,
              0.655735, 0.82874316, 0.74796075, 0.7993417, 0.8345605,
              0.68143266, 0.90320605, 0.5769709, 0.9721149, 0.53258324,
              0.98307294, 0.4804058, 0.9829783, 0.36796156, 0.99141085,
              0.24345541, 0.99082345, 0.30017138, 0.9736235], dtype=np.float32),
    np.array([5.645419, 4.169626, 7.126243, 6.0026045, 0.3532842,
              0.928315, 0.4692493, 0.9680717, 0.578683, 0.9680221,
              0.7227269, 0.9454175, 0.7741767, 0.9495983, 0.7802345,
              0.89685285, 0.8743354, 0.8478447, 0.85625464, 0.82669544,
              0.88459945, 0.8000444, 0.8956431, 0.74734426], dtype=np.float32),
    np.array([5.755994, 3.8910964, 8.680631, 5.3926454, 0.4247846,
              0.93111324, 0.6940754, 0.9203782, 0.8567455, 0.767301,
              0.9177662, 0.6054738, 0.9801044, 0.47111732, 0.9812451,
              0.34593108, 0.97122467, 0.28715244, 0.9036454, 0.26124895,
              0.8069528, 0.25324377, 0.59989274, 0.32016128], dtype=np.float32)]


class PalmAnalysisError(RuntimeError):
    pass


# ---------------------------------------------------------------- warp

def _detect_landmarks(hands, image_bgr):
    results = hands.process(cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB))
    if results.multi_hand_landmarks is None:
        return None
    return results.multi_hand_landmarks[0]


def _warp_from_landmarks(image_bgr, landmarks):
    """Rectify the palm via a homography from 21 hand landmarks."""
    image_height, image_width = image_bgr.shape[:2]
    pts = np.float32([[landmarks.landmark[i].x * image_width,
                       landmarks.landmark[i].y * image_height] for i in range(21)])
    pts_target = np.float32([[x * image_width, y * image_height]
                             for x, y in PTS_TARGET_NORMALIZED])
    matrix, _ = cv2.findHomography(pts, pts_target, cv2.RANSAC, 5.0)
    if matrix is None:
        return None
    return cv2.warpPerspective(image_bgr, matrix, (image_width, image_height),
                               borderMode=cv2.BORDER_REPLICATE)


# ------------------------------------------------------------ hand geometry

# MediaPipe hand-landmark indices
_WRIST, _THUMB_MCP, _THUMB_TIP = 0, 2, 4
_INDEX_MCP, _INDEX_TIP = 5, 8
_MIDDLE_MCP, _MIDDLE_TIP = 9, 12
_RING_MCP, _RING_TIP = 13, 16
_PINKY_MCP, _PINKY_TIP = 17, 20

# Heuristic thresholds for hand-shape classification. These are conventional,
# not validated; the raw ratios are always reported alongside so consumers can
# judge for themselves.
PALM_SQUARE_MAX_RATIO = 1.15   # palm_len/palm_width below -> "square"
FINGERS_SHORT_MAX_RATIO = 0.90  # middle-finger/palm-len below -> "short"


def _dist(a, b):
    return float(math.hypot(a.x - b.x, a.y - b.y))


def _hand_geometry(landmarks):
    """Deterministic hand proportions from MediaPipe landmarks.

    All lengths are scale-invariant ratios; mirroring does not affect them.
    Measurements come from the original (unwarped) photo, so perspective tilt
    still affects them -- they are estimates, not exact anatomy.
    """
    lm = landmarks.landmark
    palm_len = _dist(lm[_WRIST], lm[_MIDDLE_MCP]) or 1e-9
    palm_width = _dist(lm[_INDEX_MCP], lm[_PINKY_MCP]) or 1e-9
    palm_ratio = palm_len / palm_width

    finger_px = {
        "thumb": _dist(lm[_THUMB_MCP], lm[_THUMB_TIP]),
        "index": _dist(lm[_INDEX_MCP], lm[_INDEX_TIP]),
        "middle": _dist(lm[_MIDDLE_MCP], lm[_MIDDLE_TIP]),
        "ring": _dist(lm[_RING_MCP], lm[_RING_TIP]),
        "pinky": _dist(lm[_PINKY_MCP], lm[_PINKY_TIP]),
    }
    middle = finger_px["middle"] or 1e-9
    finger_norm = {k: round(v / middle, 3) for k, v in finger_px.items()}
    middle_palm_ratio = finger_px["middle"] / palm_len

    # thumb openness: angle at the wrist between thumb-tip and middle-tip rays
    v1 = (lm[_THUMB_TIP].x - lm[_WRIST].x, lm[_THUMB_TIP].y - lm[_WRIST].y)
    v2 = (lm[_MIDDLE_TIP].x - lm[_WRIST].x, lm[_MIDDLE_TIP].y - lm[_WRIST].y)
    n1 = math.hypot(*v1) or 1e-9
    n2 = math.hypot(*v2) or 1e-9
    cos_a = max(-1.0, min(1.0, (v1[0] * v2[0] + v1[1] * v2[1]) / (n1 * n2)))
    thumb_openness = math.degrees(math.acos(cos_a))

    palm_shape = "square" if palm_ratio < PALM_SQUARE_MAX_RATIO else "oblong"
    finger_class = ("short" if middle_palm_ratio < FINGERS_SHORT_MAX_RATIO else "long")
    shape_map = {("square", "short"): "earth", ("square", "long"): "air",
                 ("oblong", "short"): "fire", ("oblong", "long"): "water"}

    return {
        "method": "mediapipe_landmark_geometry",
        "palm_length_width_ratio": round(palm_ratio, 3),
        "palm_shape": palm_shape,
        "finger_lengths_vs_middle": finger_norm,
        "middle_finger_palm_ratio": round(middle_palm_ratio, 3),
        "finger_length_class": finger_class,
        "thumb_openness_deg": round(thumb_openness, 1),
        "hand_shape_heuristic": shape_map[(palm_shape, finger_class)],
        "heuristic_thresholds": {
            "palm_square_max_ratio": PALM_SQUARE_MAX_RATIO,
            "fingers_short_max_ratio": FINGERS_SHORT_MAX_RATIO,
        },
    }


# ---------------------------------------------------------------- detect

def _remove_background(image_bgr):
    img = image_bgr.copy()
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    lower = np.array([0, 20, 80], dtype="uint8")
    upper = np.array([50, 255, 255], dtype="uint8")
    mask = cv2.inRange(hsv, lower, upper)
    result = cv2.bitwise_and(img, img, mask=mask)
    _b, g, _r = cv2.split(result)
    _ret, mask = cv2.threshold(g, 10, 255, 1)
    img[mask == 255] = 255
    return img


def _load_net(weights_path):
    net = UNet(n_channels=3, n_classes=1)
    net.load_state_dict(torch.load(weights_path, map_location=torch.device("cpu"),
                                   weights_only=True))
    net.eval()
    return net


def _detect_lines(net, warped_clean_bgr):
    pil_img = Image.fromarray(cv2.cvtColor(warped_clean_bgr, cv2.COLOR_BGR2RGB))
    img = np.asarray(pil_img.resize((RESIZE_VALUE, RESIZE_VALUE),
                                    resample=Image.NEAREST)) / 255
    tensor = torch.tensor(img, dtype=torch.float32).unsqueeze(0).permute(0, 3, 1, 2)
    with torch.no_grad():
        pred = net(tensor).squeeze(0).squeeze(0).cpu().numpy()
    return (pred > 0.03).astype(np.uint8) * 255  # HxW binary mask


# ---------------------------------------------------------------- classify

def _backtrack(lines_node, temp, graph, visited_node, finished_node, node):
    end_pt = True
    for next_node in graph[node].keys():
        if not visited_node[next_node]:
            end_pt = False
            temp.append(next_node)
            visited_node[next_node] = True
            finished_node[next_node] = True
            _backtrack(lines_node, temp, graph, visited_node, finished_node, next_node)
            del temp[-1]
            visited_node[next_node] = False
    if end_pt:
        lines_node.append(list(temp))


def _group(img):
    # (1) build a graph: nodes = end points + intersection points
    count = np.zeros(img.shape)
    nodes = []
    for j in range(1, img.shape[0] - 1):
        for i in range(1, img.shape[1] - 1):
            if img[j, i] == 0:
                continue
            count[j, i] = np.count_nonzero(img[j - 1:j + 2, i - 1:i + 2]) - 1
            if count[j, i] == 1 or count[j, i] >= 3:
                nodes.append((j, i))
    nodes.sort(key=lambda x: x[0] + x[1])

    graph = {node: {} for node in nodes}
    not_visited = np.ones(img.shape)
    for node in nodes:
        y, x = node
        not_visited[y, x] = 0
        around = np.multiply(count[y - 1:y + 2, x - 1:x + 2],
                             not_visited[y - 1:y + 2, x - 1:x + 2])
        next_pos = np.transpose(np.nonzero(around))
        if next_pos.shape[0] == 0:
            continue
        for dy, dx in next_pos:
            y, x = node
            next_y = y + dy - 1
            next_x = x + dx - 1
            if dx == 0 or (dy == 0 and dx == 1):
                dy, dx = 2 - dy, 2 - dx
            temp_line = [[y, x, 0, 0], [next_y, next_x, dy - 1, dx - 1]]
            if count[next_y, next_x] == 1 or count[next_y, next_x] >= 3:
                not_visited[next_y, next_x] = 1
                graph[tuple(temp_line[0][:2])][tuple(temp_line[-1][:2])] = temp_line
                graph[tuple(temp_line[-1][:2])][tuple(temp_line[0][:2])] = list(reversed(temp_line))
                continue
            while True:
                y, x = temp_line[-1][:2]
                not_visited[y, x] = 0
                around = np.multiply(count[y - 1:y + 2, x - 1:x + 2],
                                     not_visited[y - 1:y + 2, x - 1:x + 2])
                next_pos = np.transpose(np.nonzero(around))
                if next_pos.shape[0] == 0:
                    break
                next_y = y + next_pos[0][0] - 1
                next_x = x + next_pos[0][1] - 1
                dy, dx = next_y - y, next_x - x
                if dx == -1 or (dy == -1 and dx == 0):
                    dy, dx = -dy, -dx
                temp_line.append([next_y, next_x, dy, dx])
                not_visited[next_y, next_x] = 0
                if count[next_y, next_x] == 1 or count[next_y, next_x] >= 3:
                    graph[tuple(temp_line[0][:2])][tuple(temp_line[-1][:2])] = temp_line
                    graph[tuple(temp_line[-1][:2])][tuple(temp_line[0][:2])] = list(reversed(temp_line))
                    not_visited[next_y, next_x] = 1
                    break
        not_visited[node[0], node[1]] = 1

    # (2) find all possible lines by graph backtracking
    lines_node = []
    visited_node = {node: False for node in nodes}
    finished_node = {node: False for node in nodes}
    for node in nodes:
        if not finished_node[node]:
            visited_node[node] = True
            finished_node[node] = True
            _backtrack(lines_node, [node], graph, visited_node, finished_node, node)

    # (3) filter lines with length/direction criteria
    lines = []
    for line_node in lines_node:
        num_node = len(line_node)
        if num_node == 1:
            continue
        wrong = False
        line = []
        prev, cur = None, line_node[0]
        for i in range(1, num_node):
            nxt = line_node[i]
            if i > 1 and (cur[0] - prev[0]) * (nxt[0] - cur[0]) + \
                    (cur[1] - prev[1]) * (nxt[1] - cur[1]) < 0:
                wrong = True
                break
            line.extend(graph[cur][nxt])
            prev, cur = cur, nxt
        if wrong or len(line) < 10:
            continue
        lines.append(line)
    return lines


def _extract_feature(line, image_height, image_width):
    image_size = np.array([image_height, image_width], dtype=np.float32)
    feature = np.append(np.min(line, axis=0)[:2] / image_size,
                        np.max(line, axis=0)[:2] / image_size)
    feature *= 10
    n_intervals = 10
    step = len(line) // n_intervals
    for i in range(n_intervals):
        seg = line[i * step:(i + 1) * step]
        feature = np.append(feature, np.mean(seg, axis=0)[2:])
    return feature


def _classify_lines(lines, image_height, image_width):
    classified = [None, None, None]
    line_idx = [None, None, None]
    nearest = [1e9, 1e9, 1e9]
    if not lines:
        return classified
    feature_list = np.vstack([_extract_feature(line, image_height, image_width)
                              for line in lines])
    for i in range(3):
        for j in range(len(lines)):
            if j in line_idx:
                continue
            dist = np.linalg.norm(feature_list[j] - CLUSTER_CENTERS[i])
            if dist < nearest[i]:
                nearest[i] = dist
                classified[i] = lines[j]
                line_idx[i] = j
    return classified


def _classify(mask, diagnostics=None):
    skel_img = skeletonize(mask > 0).astype(np.uint8) * 255
    lines = _group(skel_img)
    if diagnostics is not None:
        diagnostics["mask_fill_fraction"] = float(np.count_nonzero(mask) / mask.size)
        diagnostics["candidate_line_count"] = len(lines)
    return _classify_lines(lines, mask.shape[0], mask.shape[1])


# ---------------------------------------------------------------- measure

def _line_metrics(line):
    """line: list of [y, x, dy, dx] on a RESIZE_VALUE square canvas."""
    pts = np.array([[p[0], p[1]] for p in line], dtype=np.float64)
    seg = np.diff(pts, axis=0)
    length_px = float(np.sum(np.hypot(seg[:, 0], seg[:, 1])))
    chord = float(np.hypot(*(pts[-1] - pts[0]))) or 1e-9
    return {
        "present": True,
        "length_norm": round(length_px / RESIZE_VALUE, 3),
        "curvature": round(min(length_px / chord, 99.0), 3),
        "start": [round(pts[0][1] / RESIZE_VALUE, 3), round(pts[0][0] / RESIZE_VALUE, 3)],
        "end": [round(pts[-1][1] / RESIZE_VALUE, 3), round(pts[-1][0] / RESIZE_VALUE, 3)],
    }


def _landmark_thresholds(hands, warped_bgr, diagnostics=None):
    """Line-length thresholds from hand landmarks in the warped frame.

    The warp maps landmarks onto PTS_TARGET_NORMALIZED, so those constants are
    the deterministic fallback when re-detection on the warped image fails.
    """
    h, w = warped_bgr.shape[:2]
    landmarks = _detect_landmarks(hands, cv2.flip(warped_bgr, 1))
    if diagnostics is not None:
        diagnostics["landmark_template_fallback"] = landmarks is None
    if landmarks is not None:
        lm = landmarks.landmark
        zero, one = lm[0].y, lm[1].y
        five, nine, thirteen = lm[5].x, lm[9].x, lm[13].x
    else:
        # landmarks are read on a re-flipped image, so un-flip the stored x
        zero = PTS_TARGET_NORMALIZED[0][1]
        one = PTS_TARGET_NORMALIZED[1][1]
        five = 1 - PTS_TARGET_NORMALIZED[5][0]
        nine = 1 - PTS_TARGET_NORMALIZED[9][0]
        thirteen = 1 - PTS_TARGET_NORMALIZED[13][0]
    heart_thres_x = w * (1 - (nine + (five - nine) * 2 / 5))
    head_thres_x = w * (1 - (thirteen + (nine - thirteen) / 3))
    life_thres_y = h * (one + (zero - one) / 3)
    return heart_thres_x, head_thres_x, life_thres_y


def _annotate(warped_bgr, lines, hands, diagnostics=None):
    warped_rgb = cv2.cvtColor(warped_bgr, cv2.COLOR_BGR2RGB)
    mini = np.asarray(Image.fromarray(warped_rgb).resize(
        (RESIZE_VALUE, RESIZE_VALUE), resample=Image.NEAREST))
    heart_thres_x, head_thres_x, life_thres_y = _landmark_thresholds(
        hands, cv2.cvtColor(mini, cv2.COLOR_RGB2BGR), diagnostics)

    im = Image.fromarray(mini)
    draw = ImageDraw.Draw(im)
    names = ("heart", "head", "life")
    for name, line in zip(names, lines):
        if line is None:
            continue
        pts = [(p[1], p[0]) for p in line]  # (x, y)
        draw.line(pts, fill=_LINE_COLORS[name], width=3)

    metrics = {}
    for name, line in zip(names, lines):
        metrics[name] = _line_metrics(line) if line is not None else {"present": False}

    # upstream long/short tests on the classified tips
    if lines[0] is not None:
        tip_x = lines[0][0][1]
        metrics["heart"]["length_class"] = "long" if tip_x < heart_thres_x else "short"
    if lines[1] is not None:
        tip_x = lines[1][-1][1]
        metrics["head"]["length_class"] = "long" if tip_x > head_thres_x else "short"
    if lines[2] is not None:
        tip_y = lines[2][-1][0]
        metrics["life"]["length_class"] = "long" if tip_y > life_thres_y else "short"

    # fate line is not modelled by the detector
    metrics["fate"] = {"present": None, "assessed": False}

    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("ascii"), metrics


# ---------------------------------------------------------------- entry

def _quality(metrics, diagnostics):
    warnings = [f"{name}_line_not_detected" for name in _LINE_NAMES
                if not metrics[name]["present"]]
    if diagnostics["landmark_template_fallback"]:
        warnings.append("landmark_template_fallback")
    return {
        "status": "partial" if warnings else "complete",
        "warnings": warnings,
        **diagnostics,
    }


def analyze_image(image_path, weights_path):
    image = cv2.imdecode(np.fromfile(image_path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise PalmAnalysisError("could not decode image")
    if max(image.shape[:2]) > MAX_IMAGE_DIM:
        scale = MAX_IMAGE_DIM / max(image.shape[:2])
        image = cv2.resize(image, None, fx=scale, fy=scale,
                           interpolation=cv2.INTER_AREA)

    mp_hands = mp.solutions.hands
    with mp_hands.Hands(static_image_mode=True, max_num_hands=1,
                        min_detection_confidence=0.5) as hands:
        flipped = cv2.flip(image, 1)
        landmarks = _detect_landmarks(hands, flipped)
        if landmarks is None:
            raise PalmAnalysisError("no hand landmarks detected")
        geometry = _hand_geometry(landmarks)
        warped = _warp_from_landmarks(flipped, landmarks)
        if warped is None:
            raise PalmAnalysisError("homography estimation failed")
        clean = _remove_background(warped)
        net = _load_net(weights_path)
        mask = _detect_lines(net, clean)
        diagnostics = {}
        lines = _classify(mask, diagnostics)
        overlay_b64, metrics = _annotate(warped, lines, hands, diagnostics)

    return {
        "quality": _quality(metrics, diagnostics),
        "lines": metrics,
        "hand_geometry": geometry,
        "annotated_png_b64": overlay_b64,
        "warped": True,
    }
