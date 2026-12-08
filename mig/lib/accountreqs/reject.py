#
# --- BEGIN_HEADER ---
#
# reject - Rejection of account requests.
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

"""Rejection of account requests."""

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.peers.storage import (
    remove_accepted_peers_from_client,
    remove_pending_peers_from_client,
)
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.shared.configuration import Configuration


def reject_account_request(
    cfg: Configuration,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
    accreq_id: str,
) -> list[str]:
    """Reject the given account request.

    Args:
        cfg: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository.
        accreq_id: The account request ID of the account request to reject.

    Returns:
        A list of errors that occurred during the rejection.
    """
    errors: list[str] = []

    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        errors.append("account request not found")
        return errors

    try:
        accreq_repo.remove(accreq_id)
    except FileNotFoundError:
        errors.append("account request not found")
        return errors
    except Exception:
        errors.append("error removing account request")

    peer_contacts = user_repo.search(UserSearchFilter(accreq.peers_email))

    # TODO: handle more peer contacts
    peer_contact = peer_contacts[0]

    if not remove_pending_peers_from_client(
        cfg,
        peer_contact.distinguished_name,
        [accreq.distinguished_name],
    ):
        errors.append("could not remove pending peer from peer contact")

    if not remove_accepted_peers_from_client(
        cfg,
        peer_contact.distinguished_name,
        [accreq.distinguished_name],
    ):
        errors.append("could not remove accepted peer from peer contact")

    return errors
