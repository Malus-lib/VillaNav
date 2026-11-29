# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Metodos classicos: marcadores ArUco e manchas de cor. Exemplos para construir outros."""

from villanav.vision.detector import Detection

# faixas HSV do OpenCV (H de 0 a 179). Sao um ponto de partida: dependem da camera e da luz.
# O dono troca ou acrescenta cores no perfil (secao 'cores').
COLORS = {
    "vermelho": (((0, 120, 70), (10, 255, 255)), ((170, 120, 70), (179, 255, 255))),
    "verde": (((40, 80, 60), (85, 255, 255)),),
    "azul": (((95, 120, 60), (130, 255, 255)),),
    "amarelo": (((20, 100, 100), (35, 255, 255)),),
}


def find_aruco(image, dictionary="DICT_4X4_50"):
    import cv2

    if not hasattr(cv2.aruco, dictionary):
        raise ValueError(f"dicionario ArUco desconhecido: {dictionary}")
    detector = cv2.aruco.ArucoDetector(
        cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, dictionary)))
    corners, ids, _ = detector.detectMarkers(image)
    size = (image.shape[1], image.shape[0])
    found = []
    for marker, quad in zip([] if ids is None else ids.flatten(), corners):
        points = quad.reshape(-1, 2)
        box = (*points.min(axis=0).tolist(), *points.max(axis=0).tolist())
        found.append(Detection(str(int(marker)), 1.0, box, size))
    return found


def find_color(image, color, min_area_frac=0.002, colors=COLORS):
    """Manchas da cor pedida, da maior para a menor. A 'confianca' e a fracao preenchida."""
    import cv2

    if color not in colors:
        raise ValueError(f"cor desconhecida: {color}. Use: {', '.join(sorted(colors))}")
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = None
    for low, high in colors[color]:
        part = cv2.inRange(hsv, low, high)
        mask = part if mask is None else cv2.bitwise_or(mask, part)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN,
                            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)))
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    size = (image.shape[1], image.shape[0])
    minimum = min_area_frac * size[0] * size[1]
    found = []
    for contour in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(contour)
        if area < minimum:
            continue
        x, y, w, h = cv2.boundingRect(contour)
        found.append(Detection(color, min(1.0, area / (w * h)), (x, y, x + w, y + h), size))
    return found
