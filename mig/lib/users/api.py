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

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.accountreqs.permissions import check_account_requests_permit
from mig.lib.accountreqs.validation import validate_account_request_ids
from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo
from mig.lib.users.create_user import (
    CreateUserError,
    create_user_from_account_request,
)
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User


def _not_permitted_response() -> HandlerResponse:
    return create_handler_response(
        403, error="you are not permitted to manage users"
    )


def post_create(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: POST /users/create
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return _not_permitted_response()

    # TODO: dependency injection
    accreq_repo = AccountRequestRepository(configuration)
    user_repo = UserRepository(configuration)

    accreq_ids = request_info.arg_value("accreq_ids", list)
    if not accreq_ids:
        return create_handler_response(
            400, error="no account request ids given"
        )
    if not validate_account_request_ids(accreq_ids):
        return create_handler_response(
            400, error="invalid account request id(s) given"
        )

    errors: dict[str, str] = {}
    successes: list[str] = []
    for accreq_id in accreq_ids:
        try:
            _user = create_user_from_account_request(
                configuration, accreq_repo, user_repo, accreq_id
            )
            successes.append(accreq_id)
        except CreateUserError as err:
            errors[accreq_id] = err.message

    return create_handler_response(
        400 if errors else 200,
        error=(
            "one or more errors occurred creating users, see data->errors"
            if errors
            else None
        ),
        errors=errors,
        successes=successes,
    )


HANDLERS = {
    "POST /users/create": post_create,
}

NORMALIZE_INPUTS = {}
