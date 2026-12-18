#
# --- BEGIN_HEADER ---
#
# file - Functionality related to file system files.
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
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#
# --- END_HEADER ---
#

"""Functionality related to file system files."""

import os


def remove(path: str) -> None:
    """Remove a file.

    Args:
        path: path to the file to remove.

    Raises:
        FileNotFoundError: if the path does not exist.
        IsADirectoryError: if the path is a directory.
    """
    os.remove(path)
