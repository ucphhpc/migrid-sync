#
# --- BEGIN_HEADER ---
#
# templates - template data handlers for server administration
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

"""Template data handlers for server administration."""

from mig.lib.accountreqs import templates as accountreqs_tmpl
from mig.lib.csrf.templates import (
    convert_csrf_tokens_request_data,
    data_handler_csrf_tokens,
)
from mig.lib.users import templates as users_tmpl

TMPL_DATA_HANDLERS = {
    "migux.apps.admin": {
        "GET /csrf_tokens": data_handler_csrf_tokens,
        **accountreqs_tmpl.HANDLERS,
        **users_tmpl.HANDLERS,
    }
}


NORMALIZE_INPUTS_BY_PACKAGE = {
    "migux.apps.admin": {
        "GET /csrf_tokens": convert_csrf_tokens_request_data,
        **accountreqs_tmpl.NORMALIZE_INPUTS,
        **users_tmpl.NORMALIZE_INPUTS,
    }
}
