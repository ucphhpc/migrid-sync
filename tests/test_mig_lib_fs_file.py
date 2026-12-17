#
# --- BEGIN_HEADER ---
#
# test_mig_lib_fs_file - unit tests of fs file module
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

"""Unit tests for the migrid module pointed to in the filename"""

import os

from mig.lib import fs
from tests.support import MigTestCase


class TestRemove(MigTestCase):
    """Unit tests for remove."""

    def test_removes_expected_file(self) -> None:
        tmp = self.temppath("remove")
        path = os.path.join(tmp, "file")
        with open(path, "w") as file:
            file.write("file content")

        fs.remove(path)

        with self.assertRaises(FileNotFoundError):
            os.stat(path)

    def test_raises_file_not_found_error(self) -> None:
        tmp = self.temppath("remove")
        path = os.path.join(tmp, "file")

        with self.assertRaises(FileNotFoundError) as raised:
            fs.remove(path)

        self.assertEqual(raised.exception.filename, path)

    def test_raises_is_a_directory_error(self) -> None:
        tmp = self.temppath("remove")
        path = os.path.join(tmp, "file")
        os.mkdir(path)

        with self.assertRaises(IsADirectoryError) as raised:
            fs.remove(path)

        self.assertEqual(raised.exception.filename, path)
