#
# --- BEGIN_HEADER ---
#
# api - API route handlers for user management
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

"""API route handlers for user management."""

from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo
from mig.lib.users.permissions import check_users_permit
from mig.lib.users.repository import UserRepository


def not_permitted_response() -> HandlerResponse:
    """Returns a HandlerResponse when user management is not permitted."""
    return create_handler_response(
        403, error="you are not permitted to manage users"
    )


def get_summary(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: GET /users/summary
    """
    if not check_users_permit(configuration, request_info.client_id):
        return not_permitted_response()

    user_repo = UserRepository(configuration)

    summary = {"total": len(user_repo.read_all())}

    return create_handler_response(200, summary=summary)


HANDLERS = {
    "GET /users/summary": get_summary,
}
