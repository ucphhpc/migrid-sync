#
# --- BEGIN_HEADER ---
#
# summary - Summary of account requests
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

"""Summary of account requests."""

from dataclasses import asdict, dataclass

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.peers.storage import list_peers_accepted, list_peers_requested
from mig.lib.users.repository import UserRepository, UserSearchFilter


@dataclass
class AccountRequestsSummary:
    """Summary of all account requests."""

    invalid_peer_contact: int = 0
    requested: int = 0
    peer_pending: int = 0
    peer_accepted: int = 0
    total: int = 0

    def to_dict(self) -> dict[str, int]:
        """Returns a dictionary representation of the summary, directly mapping
        fields to dictionary items.
        """
        return asdict(self)


def account_requests_summary(
    configuration: object,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
) -> AccountRequestsSummary:
    """Fetch a summary of all account requests.

    Args:
        configuration: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository.

    Returns:
        A summary of total account requests, and account requests in different
        states.
    """

    all_users = list(user_repo.read_all().values())
    all_accreqs = accreq_repo.read_all()
    summary = AccountRequestsSummary(total=len(all_accreqs))

    for _accreq_id, accreq in all_accreqs:
        peer_contacts = user_repo.search(
            UserSearchFilter(accreq.peers_email), all_users
        )

        # no valid peer contact found
        if not peer_contacts:
            summary.invalid_peer_contact += 1
            continue

        # TODO: consider multiple peer contacts
        peer_contact = peer_contacts[0]

        # this account request is in the peer pending state
        peers_pending = list_peers_requested(
            configuration, peer_contact.distinguished_name
        )
        pending_peer_dns = [
            pending["distinguished_name"] for pending in peers_pending
        ]
        if accreq.distinguished_name in pending_peer_dns:
            summary.peer_pending += 1
            continue

        # this account request is in the peer accepted state
        if accreq.distinguished_name in list_peers_accepted(
            configuration, peer_contact.distinguished_name
        ):
            summary.peer_accepted += 1
            continue

        # the account request is in the requested state
        summary.requested += 1

    return summary
