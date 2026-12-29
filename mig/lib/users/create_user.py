#
# --- BEGIN_HEADER ---
#
# create_user - User creation logic.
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

"""User creation logic."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.peers.storage import list_peers_accepted
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.shared.accountstate import (
    update_account_expire_cache,
    update_account_status_cache,
)
from mig.shared.modified import mark_user_modified
from mig.shared.useradm import create_user_in_fs

from .user import User, UserAccountStatus

log = logging.getLogger(__name__)


class CreateUserError(Exception):
    """An error occurred during user creation."""

    def __init__(self, message: str) -> None:
        """Initialize a CreateUserError instance.

        Args:
            message: A string describing the error that occurred.
        """
        super().__init__(message)
        self.message = message


def _find_peer_contact(
    repository: UserRepository, accreq: AccountRequest
) -> User | None:
    """Searches the user repository for users that match the peer contact email
    of the provided account request.

    Returns:
        The matching peer contact User if found, None otherwise.
    """
    peer_search_filter = UserSearchFilter(email=accreq.peers_email)
    peer_search = repository.search(search_filter=peer_search_filter)
    if not peer_search:
        return None

    peer_contact = peer_search[0]

    if peer_contact.gdp:
        return None

    if peer_contact.distinguished_name == accreq.distinguished_name:
        return None

    if peer_contact.status not in (
        UserAccountStatus.ACTIVE,
        UserAccountStatus.TEMPORAL,
    ):
        return None

    return peer_contact


def _find_effective_expire(
    accreq: AccountRequest,
    accepted_peer: dict[str, Any],
    *,
    now: datetime,
) -> datetime | None:
    """Returns the effective expire for the user to be created by taking into
    account whether the expire should be capped by its configuration in the
    corresponding given accept peer object, and None if no valid expire can
    be found.
    """
    if accreq.expire is None:
        return None

    accepted_peer_expire = datetime.strptime(
        accepted_peer.get("expire", "1970-01-01"), "%Y-%m-%d"
    ) + timedelta(days=1, microseconds=-1)

    if accepted_peer_expire >= accreq.expire:
        return accreq.expire
    elif accreq.cap_expire and accepted_peer_expire > now:
        return accepted_peer_expire
    else:
        return None


def create_user_from_account_request(
    configuration: object,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
    accreq_id: str,
    *,
    main_id: str | None = None,
    short_id: str | None = None,
    gdp: str | None = None,
    now: datetime | None = None,
) -> User:
    """Create a user object from the given account request.

    Args:
        configuration: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository to store the user in.
        accreq_id: The ID of the account request to create a user from.
        main_id: An identifier based on the authentication method, for example
            an OIDC subject (sub) claim, a certificate ID, or an Open ID SREG
            nickname.
        short_id: A secondary identifier based on the authentication method, for
            example an OIDC/Entra ID user principal name, an Open ID SREG
            short_id, or for certificates a repeated certificate ID.
        gdp: GDP project name, if the user is a GDP user.
        now: The current time as a datetime.

    Returns:
        the created user record.
    Raises:
        CreateUserError: if preconditions are not met, for example the specified
            account request not existing or not being accepted, the peer contact
            being invalid, or an effective expiration not being found.
    """

    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        raise CreateUserError("account request not found")

    if now is None:
        now = datetime.now()

    peer_contact = _find_peer_contact(user_repo, accreq)
    if peer_contact is None:
        raise CreateUserError("could not find account request peer")

    # find accepted peer corresponding to the account request
    accepted_peers = list_peers_accepted(
        configuration, peer_contact.distinguished_name
    )
    accepted_peer = accepted_peers.get(accreq.distinguished_name)
    if accepted_peer is None:
        raise CreateUserError("account request has not been accepted")

    effective_expire = _find_effective_expire(accreq, accepted_peer, now=now)
    if effective_expire is None:
        raise CreateUserError(
            "account request expire {} vs peer expire {} prevents {} as peer"
            " contact for {}".format(
                accreq.expire,
                accepted_peer.get("expire"),
                peer_contact.distinguished_name,
                accreq.distinguished_name,
            )
        )

    user = User(
        unique_id=user_repo.generate_unique_id(),
        main_id=main_id,
        short_id=short_id,
        country=accreq.country,
        email=accreq.email,
        created=datetime.now(),
        expire=effective_expire,
        full_name=accreq.full_name,
        locality=accreq.locality,
        openid_names=accreq.openid_names,
        organization=accreq.organization,
        organizational_unit=accreq.organizational_unit,
        password=accreq.password,
        password_hash=accreq.password_hash,
        state=accreq.state,
        status=UserAccountStatus.TEMPORAL,
        peer_dns=[peer_contact.distinguished_name],
        gdp=gdp,
    )

    user_repo.save(user)

    user_dict = user.to_dict()
    update_account_expire_cache(configuration, user_dict=user_dict)
    update_account_status_cache(configuration, user_dict=user_dict)
    create_user_in_fs(
        configuration,
        client_id=accreq.distinguished_name,
        user=accreq.to_dict(),
        now=now,
        renew=False,
        force=False,
        verbose=False,
    )
    mark_user_modified(configuration, user.distinguished_name)

    return user
