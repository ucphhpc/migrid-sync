#
# --- BEGIN_HEADER ---
#
# filters - jinja2 template filters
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


"""Jinja2 template filters."""

from datetime import datetime

from jinja2 import Environment


def format_timestamp(
    ts: float, timestamp_format: str = "%Y/%m/%d %H:%M"
) -> str:
    """Filter to format a timestamp in a jinja template."""
    return datetime.fromtimestamp(ts).strftime(timestamp_format)


def add_custom_filters_to_environment(jinja_env: Environment) -> None:
    """Adds custom filters to a jinja2 environment."""
    for filter_fn in [format_timestamp]:
        jinja_env.filters[filter_fn.__name__] = filter_fn
