#
# --- BEGIN_HEADER ---
#
# api - API route handlers for account request management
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

"""API route handlers for account request management."""

from __future__ import annotations

from typing import Any

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.accountreqs.forward import account_request_forward
from mig.lib.accountreqs.permissions import check_account_requests_permit
from mig.lib.accountreqs.reject import reject_account_request
from mig.lib.accountreqs.summary import account_requests_summary
from mig.lib.accountreqs.validation import (
    validate_account_request_ids,
    validate_reject_reason,
)
from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo, unlistify
from mig.lib.users.create_user import create_user_from_account_request
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.lib.users.user import User


def get_summary(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: GET /accountreqs/summary
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    # TODO: dependency injection
    accreq_repo = AccountRequestRepository(configuration)
    user_repo = UserRepository(configuration)

    summary = account_requests_summary(configuration, accreq_repo, user_repo)

    return create_handler_response(200, summary=summary.to_dict())


def post_forward(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: POST /accountreqs/forward
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    # TODO: dependency injection
    accreq_repo = AccountRequestRepository(configuration)
    user_repo = UserRepository(configuration)

    accreq_ids = request_info.arg_value("account_request_ids", list)
    if not accreq_ids:
        return create_handler_response(
            400, error="no account request ids given"
        )
    elif not validate_account_request_ids(accreq_ids):
        return create_handler_response(
            400, error="invalid account request id(s) given"
        )

    errors: dict[str, str] = {}
    successes: list[str] = []
    for accreq_id in accreq_ids:
        accreq_error = account_request_forward(
            configuration, accreq_repo, user_repo, accreq_id
        )
        if accreq_error:
            errors[accreq_id] = accreq_error
        else:
            successes.append(accreq_id)

    return create_handler_response(
        status=400 if errors else 200,
        error=(
            "one or more errors occurred forwarding account requests, see "
            "data->errors"
        ),
        errors=errors,
        successes=successes,
    )


def post_reject_normalize_inputs(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Normalize inputs: POST /accountreqs/reject
    """
    args = dict(request_data)
    if "reject_reason" in args:
        args["reject_reason"] = unlistify(args["reject_reason"])
    return args


def post_reject(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: POST /accountreqs/reject
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    # TODO: dependency injection
    accreq_repo = AccountRequestRepository(configuration)
    user_repo = UserRepository(configuration)

    accreq_ids = request_info.arg_value("account_request_ids", list)
    if not accreq_ids:
        return create_handler_response(
            400, error="no account request ids given"
        )
    elif not validate_account_request_ids(accreq_ids):
        return create_handler_response(
            400, error="invalid account request id(s) given"
        )

    reject_reason = (
        request_info.arg_value("reject_reason", str) or "No reason given."
    )
    if reject_reason and not validate_reject_reason(reject_reason):
        return create_handler_response(400, error="invalid reject reason given")

    errors: dict[str, str] = {}
    successes: list[str] = []
    for accreq_id in accreq_ids:
        reject_error = reject_account_request(
            configuration,
            accreq_repo,
            user_repo,
            accreq_id=accreq_id,
            reason=reject_reason,
        )
        if reject_error is None:
            successes.append(accreq_id)
        else:
            errors[accreq_id] = reject_error

    return create_handler_response(
        status=400 if errors else 200,
        error="one or more errors occurred rejecting account requests",
        errors=errors,
        successes=successes,
    )


def post_create_user(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Request handler: POST /accountreqs/create_user
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    # TODO: dependency injection
    accreq_repo = AccountRequestRepository(configuration)
    user_repo = UserRepository(configuration)

    accreq_ids = request_info.arg_value("accreq_ids", list)

    errors: dict[str, str] = {}
    successes: list[str] = []
    for accreq_id in accreq_ids:
        error_or_user = create_user_from_account_request(
            configuration, accreq_repo, user_repo, accreq_id
        )
        if isinstance(error_or_user, User):
            successes.append(accreq_id)
        else:
            errors[accreq_id] = error_or_user

    return create_handler_response(
        400 if errors else 200, errors=errors, successes=successes
    )


HANDLERS_BY_PACKAGE = {
    "accountreqs": {
        "GET /summary": get_summary,
        "POST /forward": post_forward,
        "POST /reject": post_reject,
    },
}

NORMALIZE_INPUTS_BY_PACKAGE = {
    "accountreqs": {
        "POST /reject": post_reject_normalize_inputs,
    },
}
