#
# --- BEGIN_HEADER ---
#
# templates - template data handlers for user management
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

"""Template data handlers for user management."""

from typing import Any

from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo, unlistify_dict
from mig.lib.users.permissions import check_users_permit
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User
from mig.lib.users.validation import (
    validate_distinguished_name,
    validate_user_unique_id,
)

USER_TEMPLATE_FIELDS = [
    "unique_id",
    "comment",
    "country",
    "created",
    "distinguished_name",
    "email",
    "expire",
    "full_name",
    "locality",
    "openid_names",
    "organization",
    "organization_unit",
    "state",
    "role",
]


def _not_permitted_response() -> HandlerResponse:
    return create_handler_response(
        403, error="you are not permitted to manage users"
    )


def _user_template_item(user: User) -> dict[str, Any]:
    return {
        key: value
        for key, value in user.to_dict().items()
        if key in USER_TEMPLATE_FIELDS
    }


def template_data_handler_get_users_table(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the users template.

    Lists all users.
    """
    if not check_users_permit(configuration, request_info.client_id):
        return _not_permitted_response()

    try:
        offset_arg = request_info.arg_value("offset", str)
        offset = int(offset_arg) if offset_arg else 0
        if offset < 0:
            raise ValueError
    except ValueError:
        return create_handler_response(
            400, error="offset must be an integer greater than or equal to 0"
        )

    try:
        limit_arg = request_info.arg_value("limit", str)
        limit = int(limit_arg) if limit_arg else 10
        if limit < 0:
            raise ValueError
    except ValueError:
        return create_handler_response(
            400, error="limit must be an integer greater than or equal to 0"
        )

    user_repo = UserRepository(configuration)

    all_users = user_repo.read_all(offset=offset, limit=limit)
    all_tmpl_users = [_user_template_item(user) for user in all_users.values()]
    return create_handler_response(200, data=all_tmpl_users)


def template_data_handler_get_users_popup(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the users popup template.

    Finds a user matching either a given unique ID or distinguished name. Fails
    if neither are passed, or any of them are invalid, or if the user is not
    found.
    """
    if not check_users_permit(configuration, request_info.client_id):
        return _not_permitted_response()

    user_repo = UserRepository(configuration)

    user_unique_id = request_info.arg_value("user_unique_id", str)
    if user_unique_id and not validate_user_unique_id(user_unique_id):
        return create_handler_response(
            400, error="user_unique_id must be valid"
        )

    user_dn = request_info.arg_value("user_dn", str)
    if user_dn and not validate_distinguished_name(user_dn):
        return create_handler_response(400, error="user_dn must be valid")

    if user_unique_id:
        user = user_repo.read_by_unique_id(user_unique_id)
    elif user_dn:
        user = user_repo.read_by_dn(user_dn)
    else:
        return create_handler_response(
            400, error="you must specify either user_dn or user_unique_id"
        )

    if user is None:
        return create_handler_response(404, error="user not found")

    return create_handler_response(200, data=_user_template_item(user))


def normalize_inputs_get_users_table(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """
    return unlistify_dict(dict(request_data))


def normalize_inputs_get_users_popup(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """
    return unlistify_dict(dict(request_data))


HANDLERS = {
    "GET /users/table": template_data_handler_get_users_table,
    "GET /users/popup": template_data_handler_get_users_popup,
}

NORMALIZE_INPUTS = {
    "GET /users/table": normalize_inputs_get_users_table,
    "GET /users/popup": normalize_inputs_get_users_popup,
}
