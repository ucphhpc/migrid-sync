#
# --- BEGIN_HEADER ---
#
# encoding - Encoding and decoding of bytes
# Copyright (C) 2003-2026  The MiG Project by the Science HPC Center at UCPH
#
# This file is part of MiG.
#
# MiG is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation; either version 2 of the License, or
# (at your option) any later version.
#
# MiG is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301,
# USA.
#
# -- END_HEADER ---
#

"""Encoding and decoding of bytes."""

from __future__ import annotations


def make_bytes(value: str | bytes, encoding: str = "utf-8") -> bytes:
    """Accepts a `str` or `bytes` value and ensures sure it is returned as
    `bytes` by encoding the value if it is `str`, and passing on `bytes` values
    as is.

    Args:
        value: The value to ensure is `bytes`.

    Returns:
        The `bytes` value made from the given value.

    Raises:
        TypeError: if the given value is neither `str` nor `bytes`.
    """
    if isinstance(value, bytes):
        return value
    elif isinstance(value, str):
        return value.encode(encoding=encoding)
    else:
        raise TypeError(
            "expected value to be 'str' or 'bytes', got {!r}".format(
                type(value).__name__
            )
        )


def make_str(value: str | bytes, encoding: str = "utf-8") -> str:
    """Accepts a `str` or `bytes` value and ensures sure it is returned as
    `str` by decoding the value if it is `bytes`, and passing on `str` values
    as is.

    Args:
        value: The value to ensure is a `str`.

    Returns:
        The `str` value made from the given value.

    Raises:
        TypeError: if the given value is neither `str` nor `bytes`.
    """
    if isinstance(value, str):
        return value
    elif isinstance(value, bytes):
        return value.decode(encoding=encoding)
    else:
        raise TypeError(
            "expected value to be 'str' or 'bytes', got {!r}".format(
                type(value).__name__
            )
        )
