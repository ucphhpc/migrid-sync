#
# --- BEGIN_HEADER ---
#
# api - API route handlers for server administration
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

"""API route handlers for server administration."""

from mig.lib.accountreqs import api as accountreqs_api

HANDLERS_BY_PACKAGE = {
    "admin": {
        "GET /accountreqs/summary": accountreqs_api.get_summary,
        "POST /accountreqs/forward": accountreqs_api.post_forward,
        "POST /accountreqs/reject": accountreqs_api.post_reject,
    },
}

NORMALIZE_INPUTS_BY_PACKAGE = {
    "admin": {
        "POST /accountreqs/reject": accountreqs_api.post_reject_normalize_inputs,
    },
}
