#
# --- BEGIN_HEADER ---
#
# test_mig_lib_users_create_user - Unit tests for mig.lib.users.create_user.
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

"""Unit tests for mig.lib.users.create_user."""

import os
from datetime import datetime, timedelta

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.peers.storage import (
    add_accepted_peers_to_client,
    list_peers_accepted,
    update_peers_accepted,
)
from mig.lib.users.create_user import create_user_from_account_request
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User, UserAccountStatus
from mig.shared.defaults import user_db_filename
from mig.shared.pwcrypto import make_hash, scramble_password
from mig.shared.serial import dump
from mig.shared.useradm import create_user_in_fs
from tests.support import MigTestCase

TEST_SALT = "12345678"
TEST_PASSWORD = "password"
TEST_PASSWORD_SCRAMBLE = str(scramble_password(TEST_SALT, TEST_PASSWORD))
TEST_PASSWORD_HASH = make_hash(TEST_PASSWORD)

TEST_NOW = datetime(2026, 8, 1, 12, 0, 0)
TEST_EXPIRE = (TEST_NOW + timedelta(days=31)).strftime("%Y-%m-%d")
TEST_PEER_CONTACT = User(
    unique_id="a" * 64,
    main_id=None,
    short_id=None,
    country="DK",
    email="peercontact@ku.dk",
    created=None,
    expire=None,
    full_name="Peer Contact",
    locality="",
    state="NA",
    openid_names=[],
    organization="University of Copenhagen",
    organizational_unit="",
    password=TEST_PASSWORD_SCRAMBLE,
    password_hash=TEST_PASSWORD_HASH,
    status=UserAccountStatus.ACTIVE,
    peer_dns=[],
)

def test_account_request() -> AccountRequest:
    return AccountRequest(
        comment="A comment",
        country="DK",
        created=datetime(2020, 1, 1, 12, 0, 0),
        email="external@example.com",
        expire=datetime(2021, 1, 1, 12, 0, 0),
        full_name="Full Name",
        locality="Copenhagen",
        openid_names=[],
        organization="Organization",
        organizational_unit="Unit",
        path="",
        password=TEST_PASSWORD_SCRAMBLE,
        password_hash=TEST_PASSWORD_HASH,
        peers_email=TEST_PEER_CONTACT.email,
        peers_full_name=TEST_PEER_CONTACT.full_name,
        state="NA",
    )


class TestCreateUserFromAccountRequest(MigTestCase):
    """Unit tests for the create_user_from_account_request function."""

    def _provide_configuration(self):
        return "testconfig"

    def before_each(self) -> None:
        os.mkdir(self.configuration.user_db_home)
        os.mkdir(self.configuration.mig_system_files)
        os.mkdir(self.configuration.user_home)
        os.mkdir(self.configuration.user_settings)
        os.mkdir(self.configuration.user_cache)
        os.mkdir(self.configuration.mrsl_files_dir)
        os.mkdir(self.configuration.resource_pending)

        dump(
            {}, os.path.join(self.configuration.user_db_home, user_db_filename)
        )

        create_user_in_fs(
            self.configuration,
            client_id=TEST_PEER_CONTACT.distinguished_name,
            user=TEST_PEER_CONTACT.to_dict(),
            now=TEST_NOW,
            renew=False,
            force=False,
            verbose=False,
        )
        UserRepository(self.configuration).save(TEST_PEER_CONTACT)

    def test_created_user_can_be_read_from_repository(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        accreq = test_account_request()
        accreq_id = accreq_repo.save(accreq)
        add_accepted_peers_to_client(
            self.configuration,
            client_id=TEST_PEER_CONTACT.distinguished_name,
            peers_dict={
                accreq.distinguished_name: {"expire": TEST_EXPIRE}
            },
        )

        user = create_user_from_account_request(
            self.configuration, accreq_repo, user_repo, accreq_id
        )
        actual = user_repo.read_all()

        assert isinstance(user, User)
        expected = {
            TEST_PEER_CONTACT.distinguished_name: TEST_PEER_CONTACT,
            user.distinguished_name: user,
        }
        assert expected == actual

    def test_50_unique_ids_are_different(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)

        unique_ids = set()
        for i in range(50):
            accreq = test_account_request()
            accreq.email = "external{}@example.com".format(i)
            accreq_id = accreq_repo.save(accreq)
            add_accepted_peers_to_client(
                self.configuration,
                client_id=TEST_PEER_CONTACT.distinguished_name,
                peers_dict={accreq.distinguished_name: {"expire": TEST_EXPIRE}},
            )
            user = create_user_from_account_request(
                self.configuration, accreq_repo, user_repo, accreq_id
            )
            assert isinstance(user, User)
            unique_ids.add(user.unique_id)

        self.assertEqual(len(unique_ids), 50)
