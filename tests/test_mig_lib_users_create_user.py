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

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.peers.storage import add_accepted_peers_to_client
from mig.lib.users.create_user import (
    CreateUserError,
    create_user_from_account_request,
)
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User
from mig.shared.defaults import user_db_filename
from mig.shared.serial import dump
from mig.shared.useradm import create_user_in_fs
from tests.support import MigTestCase
from tests.support.useraccount import (
    TEST_PEER_CONTACT_EMAIL,
    TEST_PEER_CONTACT_FULL_NAME,
    test_account_request,
    test_user,
)

TEST_PEER_CONTACT = test_user(
    full_name=TEST_PEER_CONTACT_FULL_NAME, email=TEST_PEER_CONTACT_EMAIL
)
TEST_NOW = datetime(2026, 8, 1, 12, 0, 0)
TEST_EXPIRE = TEST_NOW + timedelta(days=31)
TEST_EXPIRE_DATE = TEST_EXPIRE.strftime("%Y-%m-%d")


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

    def test_non_existing_account_request_raises_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        nonexisting_accreq_id = "tmp12345678"

        with self.assertRaises(CreateUserError) as raised:
            _ = create_user_from_account_request(
                self.configuration,
                accreq_repo,
                user_repo,
                nonexisting_accreq_id,
            )

        self.assertEqual(raised.exception.message, "account request not found")

    def test_non_existing_peer_contact_raises_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        accreq = test_account_request(
            peers_email="nonexistingpeer@example.com", expire=TEST_EXPIRE
        )
        accreq_id = accreq_repo.save(accreq)

        with self.assertRaises(CreateUserError) as raised:
            _ = create_user_from_account_request(
                self.configuration, accreq_repo, user_repo, accreq_id
            )

        self.assertEqual(
            raised.exception.message, "could not find account request peer"
        )

    def test_not_accepted_account_request_raises_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        accreq = test_account_request()
        accreq_id = accreq_repo.save(accreq)

        with self.assertRaises(CreateUserError) as raised:
            _ = create_user_from_account_request(
                self.configuration, accreq_repo, user_repo, accreq_id
            )

        self.assertEqual(
            raised.exception.message, "account request has not been accepted"
        )

    def test_no_effective_expire_raises_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        accreq = test_account_request(expire=TEST_EXPIRE)
        accreq_id = accreq_repo.save(accreq)
        now = TEST_EXPIRE - timedelta(days=1)
        accepted_peer_expire = now - timedelta(days=1)
        accepted_peer_expire_date = accepted_peer_expire.strftime("%Y-%m-%d")
        add_accepted_peers_to_client(
            self.configuration,
            client_id=TEST_PEER_CONTACT.distinguished_name,
            peers_dict={
                accreq.distinguished_name: {"expire": accepted_peer_expire_date}
            },
        )

        with self.assertRaises(CreateUserError) as raised:
            _ = create_user_from_account_request(
                self.configuration, accreq_repo, user_repo, accreq_id, now=now
            )

        expected_error_message = (
            "account request expire {} vs peer expire {} prevents {} as peer"
            " contact for {}"
        ).format(
            accreq.expire,
            accepted_peer_expire_date,
            TEST_PEER_CONTACT.distinguished_name,
            accreq.distinguished_name,
        )

        self.assertEqual(
            raised.exception.message,
            expected_error_message,
        )

    def test_created_user_can_be_read_from_repository(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        user_repo = UserRepository(self.configuration)
        accreq = test_account_request()
        accreq_id = accreq_repo.save(accreq)
        add_accepted_peers_to_client(
            self.configuration,
            client_id=TEST_PEER_CONTACT.distinguished_name,
            peers_dict={
                accreq.distinguished_name: {"expire": TEST_EXPIRE_DATE}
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
            accreq = test_account_request(
                email="external{}@example.com".format(i)
            )
            accreq_id = accreq_repo.save(accreq)
            add_accepted_peers_to_client(
                self.configuration,
                client_id=TEST_PEER_CONTACT.distinguished_name,
                peers_dict={
                    accreq.distinguished_name: {"expire": TEST_EXPIRE_DATE}
                },
            )
            user = create_user_from_account_request(
                self.configuration, accreq_repo, user_repo, accreq_id
            )
            assert isinstance(user, User)
            unique_ids.add(user.unique_id)

        self.assertEqual(len(unique_ids), 50)
