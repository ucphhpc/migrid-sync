#
# --- BEGIN_HEADER ---
#
# forward - Forwarding of account requests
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

"""Forwarding of account requests."""

from __future__ import annotations

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.peers.storage import add_pending_peers_to_client
from mig.lib.users.repository import UserRepository, UserSearchFilter


def account_request_forward(
    configuration: object,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
    accreq_id: str,
) -> str | None:
    """Forward the account request specified by the given account request ID, or
    return an error message.

    Args:
        configuration: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository.
        accreq_id: The account request ID of the account request to forward.

    Returns:
        None if forwarding was successful, and an error message otherwise.
    """

    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        return "account request not found"

    peer_contacts = user_repo.search(UserSearchFilter(accreq.peers_email))
    if not peer_contacts:
        return "no valid peer contact found"

    # TODO: handle more peer contacts
    peer_contact = peer_contacts[0]

    if not add_pending_peers_to_client(
        configuration,
        peer_contact.distinguished_name,
        [(accreq.distinguished_name, accreq.to_dict())],
    ):
        return "error occurred adding pending peer to peer contact"

    return None
