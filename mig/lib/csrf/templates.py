#
# --- BEGIN_HEADER ---
#
# templates - template data handlers for cross-site request forgery (csrf)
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

"""Template data handlers for cross-site request forgery (csrf)"""

from typing import Any

from mig.lib.api_helpers import HandlerResponse, create_handler_response
from mig.lib.reqinfo import RequestInfo, uncommaify, unlistify, unlistify_dict
from mig.shared.pwcrypto import make_csrf_token
from mig.shared.safeinput import (
    valid_csrf_request_field,
    valid_template_field,
    validated_input,
)


def convert_csrf_tokens_request_data(
    request_data: dict[str, Any],
) -> dict[str, Any]:
    """
    Convert MiG style wrapped request data to a standard data structure.
    """

    args = unlistify_dict(request_data)
    requests = uncommaify(unlistify(request_data.pop("requests", "")))
    args["requests"] = requests

    # We have to ensure that the expected fields are present
    # as required by the underlying csrf_tokens.html.jinja template
    # in migux is included in the request_info.args list as it is used
    # to extract the csrf tokens to render the template.
    fields = ["tokens", "method", "operation"]
    args["fields"] = fields
    return args


def validate_csrf_requests_input(
    csrf_args: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validates the input of a peer search

    csrf_args: {"requests": [], "fields": []}
    """

    # The query can either be a peer label or an email
    # Therefore we need to check against both kinds.
    signature = {"requests": [""], "fields": [""]}
    accepted, rejected = validated_input(
        csrf_args,
        signature,
        type_override={
            "requests": valid_csrf_request_field,
            "fields": valid_template_field,
        },
        list_wrap=True,
    )
    # We skip unlisting fields since this is expected to be a list
    return accepted, unlistify_dict(rejected)


def data_handler_csrf_tokens(
    configuration: object, request_info: RequestInfo
) -> HandlerResponse:
    """
    Data preparation function for GET /csrf_tokens for multiple migux apps.

    This function is responsible for generating csrf tokens for the
    specific requests.
    The requests are expected to be a list of strings,
    that each contains the particular method and operation for which
    a csrf token should be generated.

    An example of the requests parameter could be:
    {
        "requests": ["method=POST&operation=/peers/peer_accept",
                     "method=POST&operation=/peers/peer_reject"]
    }
    """

    # Validate the requests parameter
    accepted, rejected = validate_csrf_requests_input(request_info.args)
    if not accepted or rejected:
        return create_handler_response(
            400,
            error="failed to validate the request for csrf tokens for the specific arguments, error: %s"
            % rejected,
        )

    accepted_requests = accepted["requests"]
    token_errors, tokens = {}, []
    for request_object in accepted_requests:
        if "&" not in request_object:
            token_errors[request_object] = "missing & in csrf token request"
            continue
        request_object_split = request_object.split("&")
        if len(request_object_split) != 2:
            token_errors[request_object] = (
                "in a csrf request, only a single & is valid to deliminate the method and operation"
            )
            continue

        method_obj, operation_obj = (
            request_object_split[0],
            request_object_split[1],
        )

        method_split = method_obj.split("=")
        if len(method_split) != 2:
            token_errors[request_object] = (
                "in a csrf request, only a single method assignment via = is allowed"
            )
            continue
        method = method_split[1]

        operation_split = operation_obj.split("=")
        if len(operation_split) != 2:
            token_errors[request_object] = (
                "in a csrf request, only a single operation assignment via = is allowed"
            )
            continue
        operation = operation_split[1]

        token = make_csrf_token(
            configuration, method, operation, request_info.client_id
        )
        tokens.append(
            {"token": token, "method": method, "operation": operation}
        )

    if token_errors:
        return create_handler_response(
            400,
            error="failed to generate csrf tokens for the following requests: %s"
            % token_errors,
        )

    return create_handler_response(200, data=tokens)
