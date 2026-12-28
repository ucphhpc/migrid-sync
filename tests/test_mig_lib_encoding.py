#
# --- BEGIN_HEADER ---
#
# test_mig_lib_encoding - Unit tests for mig.lib.encoding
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

"""Unit tests for mig.lib.encoding"""

from mig.lib.encoding import make_bytes, make_str
from tests.support import MigTestCase


class TestMakeBytes(MigTestCase):
    """Unit test of make_bytes."""

    def test_returns_type_error(self) -> None:
        with self.assertRaises(TypeError) as err:
            make_bytes(5)  # type: ignore

        self.assertEqual(
            err.exception.args,
            ("expected value to be 'str' or 'bytes', got 'int'",),
        )

    def test_returns_same_byte_argument(self) -> None:
        expected = b"abc123"

        actual = make_bytes(expected)

        self.assertEqual(actual, expected)

    def test_returns_encoded_str_argument(self) -> None:
        expected = "abc123"

        actual = make_bytes(expected)

        self.assertEqual(actual, expected.encode(encoding="utf-8"))


class TestMakeStr(MigTestCase):
    """Unit test of make_str."""

    def test_returns_type_error(self) -> None:
        with self.assertRaises(TypeError) as err:
            make_str(5)  # type: ignore

        self.assertEqual(
            err.exception.args,
            ("expected value to be 'str' or 'bytes', got 'int'",),
        )

    def test_returns_same_str_argument(self) -> None:
        expected = "abc123"

        actual = make_str(expected)

        self.assertEqual(actual, expected)

    def test_returns_decoded_bytes_argument(self) -> None:
        expected = b"abc123"

        actual = make_str(expected)

        self.assertEqual(actual, expected.decode(encoding="utf-8"))
