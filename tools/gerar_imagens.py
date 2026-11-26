#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Gera imagens de teste (marcador ArUco 7 no centro) em dados/exemplo/."""

import os

import cv2
import numpy as np


def scene(center=(320, 240), marker=7, color=None):
    image = np.full((480, 640, 3), 200, np.uint8)
    x, y = center
    if color is not None:
        cv2.circle(image, (x, y), 40, color, -1)
    elif marker is not None:
        dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
        image[y - 70:y + 70, x - 70:x + 70] = 255
        image[y - 50:y + 50, x - 50:x + 50] = cv2.aruco.generateImageMarker(
            dictionary, marker, 100)[..., None]
    return image


if __name__ == "__main__":
    folder = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dados", "exemplo")
    os.makedirs(folder, exist_ok=True)
    cv2.imwrite(os.path.join(folder, "marcador.png"), scene())
    print(os.path.normpath(folder))
