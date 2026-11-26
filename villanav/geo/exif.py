# SPDX-License-Identifier: AGPL-3.0-or-later
# Copyright (C) 2026 Mateus Correia
"""Escreve a posicao GPS no EXIF de um JPEG e as linhas do geo.txt do OpenDroneMap."""

from fractions import Fraction

GEO_HEADER = "EPSG:4326"


def _dms(value):
    value = abs(value)
    degrees = int(value)
    minutes = int((value - degrees) * 60)
    seconds = Fraction((value - degrees - minutes / 60) * 3600).limit_denominator(100000)
    return ((degrees, 1), (minutes, 1), (seconds.numerator, seconds.denominator))


def write_gps_exif(path, lat, lon, alt_m, heading=None):
    import piexif

    gps = {
        piexif.GPSIFD.GPSVersionID: (2, 3, 0, 0),
        piexif.GPSIFD.GPSLatitudeRef: b"N" if lat >= 0 else b"S",
        piexif.GPSIFD.GPSLatitude: _dms(lat),
        piexif.GPSIFD.GPSLongitudeRef: b"E" if lon >= 0 else b"W",
        piexif.GPSIFD.GPSLongitude: _dms(lon),
        piexif.GPSIFD.GPSAltitudeRef: 0 if alt_m >= 0 else 1,
        piexif.GPSIFD.GPSAltitude: (int(round(abs(alt_m) * 100)), 100),
    }
    if heading is not None:
        gps[piexif.GPSIFD.GPSImgDirectionRef] = b"T"
        gps[piexif.GPSIFD.GPSImgDirection] = (int(round(heading % 360 * 100)), 100)
    piexif.insert(piexif.dump({"GPS": gps}), path)


def geo_line(name, pose):
    """imagem lon lat alt yaw pitch roll"""
    return (f"{name} {pose['lon']:.8f} {pose['lat']:.8f} {pose['alt']:.3f} "
            f"{pose['yaw'] % 360:.2f} {pose['pitch']:.2f} {pose['roll']:.2f}")
