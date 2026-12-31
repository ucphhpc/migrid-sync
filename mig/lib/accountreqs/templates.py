#
# --- BEGIN_HEADER ---
#
# templates - template data handlers for account requests management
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

"""Template data handlers for account requests management."""

from __future__ import annotations

from typing import Any

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.accountreqs.permissions import check_account_requests_permit
from mig.lib.accountreqs.search import (
    AccountRequestState,
    search_account_requests,
)
from mig.lib.accountreqs.validation import (
    validate_account_request_id,
    validate_distinguished_name,
    validate_query,
    validate_user_unique_id,
)
from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.csrf.templates import (
    convert_csrf_tokens_request_data,
    data_handler_csrf_tokens,
)
from mig.lib.reqinfo import RequestInfo, unlistify_dict
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User

ACCOUNT_REQUEST_TEMPLATE_FIELDS = [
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
    "peers_full_name",
    "peers_email",
]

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


def _parse_account_request_state(state: str) -> AccountRequestState | None:
    if state == "":
        return None
    return AccountRequestState(state)


def _account_request_template_item(
    accreq_id: str, accreq: AccountRequest
) -> dict[str, Any]:
    return {
        key: value
        for key, value in accreq.to_dict().items()
        if key in ACCOUNT_REQUEST_TEMPLATE_FIELDS
    } | {"accreq_id": accreq_id}


def _user_template_item(user: User) -> dict[str, Any]:
    return {
        key: value
        for key, value in user.to_dict().items()
        if key in USER_TEMPLATE_FIELDS
    }


def template_data_handler_get_accountreqs_table(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the account requests template.

    Filters account requests by the given query and state arguments.
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    user_repo = UserRepository(configuration)
    accreq_repo = AccountRequestRepository(configuration)

    query = request_info.arg_value("query", str)
    if not validate_query(query):
        return create_handler_response(400, error="invalid query")

    try:
        state_arg = request_info.arg_value("state", str)
        state = _parse_account_request_state(state_arg)
    except ValueError:
        return create_handler_response(
            400, error="invalid state {!r}".format(state_arg)
        )

    accreqs = search_account_requests(
        configuration,
        user_repo,
        accreq_repo,
        query=query,
        state=state,
    )

    return create_handler_response(
        status=200,
        data=[
            _account_request_template_item(accreq_id, accreq)
            for accreq_id, accreq in accreqs
        ],
    )


def template_data_handler_get_accountreqs_view(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the account requests view template.

    Finds a account request by the given ID. Fails if the the ID is invalid, or
    if the account request is not found.
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    accreq_repo = AccountRequestRepository(configuration)

    accreq_id = request_info.arg_value("accreq_id", str)
    if not accreq_id or not validate_account_request_id(accreq_id):
        return create_handler_response(
            400, error="a valid account request id must be provided"
        )

    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        return create_handler_response(404, error="account request not found")

    return create_handler_response(
        200, data=_account_request_template_item(accreq_id, accreq)
    )


def template_data_handler_get_users(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the users template.

    Lists all users.
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

    user_repo = UserRepository(configuration)

    users = [
        _user_template_item(user) for user in user_repo.read_all().values()
    ]
    return create_handler_response(200, data=users)


def template_data_handler_get_users_view(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """Handles data for the users view template.

    Finds a user matching either a given unique ID or distinguished name. Fails
    if neither are passed, or any of them are invalid, or if the user is not
    found.
    """
    if not check_account_requests_permit(configuration, request_info.client_id):
        return create_handler_response(
            403, error="you are not permitted to manage account requests"
        )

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


def normalize_inputs_get_accountreqs_table(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """
    return unlistify_dict(dict(request_data))


def normalize_inputs_get_accountreqs_view(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """
    return unlistify_dict(dict(request_data))


def normalize_inputs_get_accountreqs_users_view(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """
    return unlistify_dict(dict(request_data))


TMPL_DATA_HANDLERS = {
    "migux.apps.accountreqs": {
        "GET /table": template_data_handler_get_accountreqs_table,
        "GET /view": template_data_handler_get_accountreqs_view,
        "GET /csrf_tokens": data_handler_csrf_tokens,
        "GET /users": template_data_handler_get_users,
        "GET /users/view": template_data_handler_get_users_view,
    }
}


NORMALIZE_INPUTS_BY_PACKAGE = {
    "migux.apps.accountreqs": {
        "GET /csrf_tokens": convert_csrf_tokens_request_data,
        "GET /table": normalize_inputs_get_accountreqs_table,
        "GET /view": normalize_inputs_get_accountreqs_view,
        "GET /users/view": normalize_inputs_get_accountreqs_users_view,
    }
}
