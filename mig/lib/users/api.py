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

from typing import Any

from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo, unlistify
from mig.lib.users.permissions import check_users_permit
from mig.lib.users.repository import UserRepository
from mig.lib.users.validation import validate_distinguished_name
from mig.shared.auth import reset_twofactor_key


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


def post_reset_twofactor_key(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: POST /users/reset_twofactor_key
    """
    if not check_users_permit(configuration, request_info.client_id):
        return not_permitted_response()

    user_dn = request_info.arg_value("user_dn", str)
    if not validate_distinguished_name(user_dn):
        return create_handler_response(
            400, error="user_dn must be a valid x509 distinguished name"
        )

    user_repo = UserRepository(configuration)
    if user_repo.read_by_dn(user_dn) is None:
        return create_handler_response(404, error="user not found")

    success = reset_twofactor_key(user_dn, configuration) != False
    return create_handler_response(
        status=200 if success else 500,
        error=(
            "error occurred resetting two-factor authentication key for "
            "{}".format(user_dn)
            if not success
            else None
        ),
    )


def post_reset_twofactor_normalize_inputs(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Normalize inputs: POST /users/reset_twofactor
    """
    args = dict(request_data)
    if "user_dn" in args:
        args["user_dn"] = unlistify(args["user_dn"])
    return args


HANDLERS = {
    "GET /users/summary": get_summary,
    "POST /users/reset_twofactor_key": post_reset_twofactor_key,
}

NORMALIZE_INPUTS = {
    "POST /users/reset_twofactor_key": post_reset_twofactor_normalize_inputs,
}
