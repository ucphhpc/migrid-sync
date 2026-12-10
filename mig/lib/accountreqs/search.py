#
# --- BEGIN_HEADER ---
#
# search - Search account requests.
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

"""Search account requests."""

from __future__ import annotations

from enum import Enum

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.peers.storage import list_peers_accepted, list_peers_requested
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.lib.users.user import User


class AccountRequestState(Enum):
    """The state of an account request."""

    REQUESTED = "requested"
    PENDING = "pending"
    ACCEPTED = "accepted"
    INVALID_PEER_CONTACT = "invalid_peer_contact"


def _find_account_request_state(
    configuration: object,
    user_repo: UserRepository,
    all_users: list[User],
    accreq: AccountRequest,
) -> AccountRequestState:
    """Find the AccountRequestState for the given account request."""

    peer_contacts = user_repo.search(
        UserSearchFilter(accreq.peers_email), all_users
    )

    if len(peer_contacts) == 0:
        return AccountRequestState.INVALID_PEER_CONTACT

    # TODO: handle multiple peer contacts
    pending_peers = list_peers_requested(
        configuration, peer_contacts[0].distinguished_name
    )
    if any(
        accreq.distinguished_name == penpeer["distinguished_name"]
        for penpeer in pending_peers
    ):
        return AccountRequestState.PENDING

    # TODO: handle multiple peer contacts
    accepted_peers = list_peers_accepted(
        configuration, peer_contacts[0].distinguished_name
    )
    if any(
        accreq.distinguished_name == accpeer_dn for accpeer_dn in accepted_peers
    ):
        return AccountRequestState.ACCEPTED

    return AccountRequestState.REQUESTED


def _match_query_with_account_request(
    query: str, accreq: AccountRequest
) -> bool:
    """Return True if any masked, normalized field value matches the normalized
    query, and False otherwise.
    """

    query = query.strip().lower()
    masked_data = accreq.to_masked_dict()

    return any(
        query in str(value).strip().lower() for value in masked_data.values()
    )


def search_account_requests(
    configuration: object,
    user_repo: UserRepository,
    accreq_repo: AccountRequestRepository,
    *,
    query: str | None = None,
    state: AccountRequestState | None = None,
) -> list[tuple[str, AccountRequest]]:
    """Search account requests matching the given query and of the given state.

    Args:
        configuration: The MiG server configuration.
        user_repo: The user repositoriy.
        accreq_repo: The account request repository.
        query: A query string to match all stringified fields of the account
            request record with.
        state: The state of account requests to return.

    Returns:
        All account request IDs and account requests for all of the given state,
        and matching the query.
    """

    filtered_accreqs = []
    all_users = list(user_repo.read_all().values())

    for accreq_id, accreq in accreq_repo.read_all():
        if query and not _match_query_with_account_request(query, accreq):
            continue

        if state:
            accreq_state = _find_account_request_state(
                configuration, user_repo, all_users, accreq
            )
            if accreq_state != state:
                continue

        filtered_accreqs.append((accreq_id, accreq))

    # sort by email
    return sorted(filtered_accreqs, key=lambda pair: pair[1].email)
