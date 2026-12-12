#
# --- BEGIN_HEADER ---
#
# test_mig_lib_templates_filters - Unit tests for custom jinja2 template filters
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

"""Unit tests for custom jinja2 template filters."""

from datetime import datetime

from jinja2 import Environment, FunctionLoader

from mig.lib.templates.filters import (
    add_custom_filters_to_environment,
    format_timestamp,
)
from tests.support import MigTestCase

TEST_DATETIME = datetime(2021, 2, 3, 4, 5, 6)


def _create_jinja2_environment(templates: dict[str, str]) -> Environment:
    """Create a jinja2 environment with the given templates."""
    loader = FunctionLoader(lambda name: templates[name])
    return Environment(loader=loader)


class TestFormatTimestamp(MigTestCase):
    """Unit tests for added custom jinja2 template filters."""

    def test_returns_expected_default_format(self) -> None:
        ts = TEST_DATETIME.timestamp()
        actual = format_timestamp(ts)

        expected = "2021/02/03 04:05"
        self.assertEqual(actual, expected)

    def test_returns_expected_formatted_value(self) -> None:
        ts = TEST_DATETIME.timestamp()
        actual = format_timestamp(ts, timestamp_format="%d-%m-%Y")

        expected = "03-02-2021"
        self.assertEqual(actual, expected)


class TestAddCustomFiltersToEnvironment(MigTestCase):
    """Unit tests for added custom jinja2 template filters."""

    def test_format_timestamp(self) -> None:
        templates = {
            "template.jinja2": (
                "{{ timestamp | format_timestamp }}\n"
                "{{ timestamp | format_timestamp('%d-%m-%Y') }}"
            )
        }
        env = _create_jinja2_environment(templates)
        add_custom_filters_to_environment(env)

        actual = env.get_template("template.jinja2").render(
            timestamp=TEST_DATETIME.timestamp()
        )
        expected = "2021/02/03 04:05\n03-02-2021"

        self.assertEqual(actual, expected)
