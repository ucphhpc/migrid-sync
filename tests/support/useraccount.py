#
# --- BEGIN_HEADER ---
#
# useraccount - test helpers for users and accounts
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

"""Helper functions for users and accounts related tests."""

from datetime import datetime

from mig.lib.accountreqs import AccountRequest
from mig.lib.users.user import User, UserAccountStatus
from mig.shared.pwcrypto import make_hash, scramble_password

TEST_SALT = "12345678"
TEST_PASSWORD = "password"
TEST_PASSWORD_SCRAMBLE = str(scramble_password(TEST_SALT, TEST_PASSWORD))
TEST_PASSWORD_HASH = make_hash(TEST_PASSWORD)
TEST_ACCOUNT_REQUEST_EMAIL = "external@example.com"
TEST_USER_FULL_NAME = "User Full Name"
TEST_USER_EMAIL = "user@example.com"
TEST_PEER_CONTACT_EMAIL = "peer@unit.organization.edu"
TEST_PEER_CONTACT_FULL_NAME = "Peer Contact Full Name"
TEST_EXPIRE = datetime(2021, 1, 1, 12, 0, 0)


def test_account_request(
    *,
    email: str = TEST_ACCOUNT_REQUEST_EMAIL,
    full_name: str = "Full Name",
    peers_email: str = TEST_PEER_CONTACT_EMAIL,
    peers_full_name: str = TEST_PEER_CONTACT_FULL_NAME,
    expire: datetime | None = None,
) -> AccountRequest:
    """Returns a test account request record, with default values."""
    return AccountRequest(
        comment="A comment",
        country="DK",
        created=datetime(2020, 1, 1, 12, 0, 0),
        email=email,
        expire=expire or TEST_EXPIRE,
        full_name=full_name,
        locality="Copenhagen",
        openid_names=[],
        organization="Organization",
        organizational_unit="Unit",
        path="",
        password=TEST_PASSWORD_SCRAMBLE,
        password_hash=TEST_PASSWORD_HASH,
        peers_email=peers_email,
        peers_full_name=peers_full_name,
        state="NA",
        auth=["migoid"],
    )


def test_user(
    *,
    email: str = TEST_USER_EMAIL,
    full_name: str = TEST_USER_FULL_NAME,
    expire: datetime | None = None,
) -> User:
    """Returns a test user record, with default values."""
    return User(
        unique_id="some-unique-id",
        main_id=None,
        short_id=None,
        country="DK",
        email=email,
        created=datetime(2020, 1, 1, 12, 0, 0),
        expire=expire or datetime(2021, 1, 1, 12, 0, 0),
        full_name=full_name,
        locality="Copenhagen",
        openid_names=[],
        organization="Organization",
        organizational_unit="Unit",
        password=TEST_PASSWORD_SCRAMBLE,
        password_hash=TEST_PASSWORD_HASH,
        status=UserAccountStatus.ACTIVE,
        peer_dns=[],
        state="NA",
    )
