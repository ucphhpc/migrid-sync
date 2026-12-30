#
# --- BEGIN_HEADER ---
#
# test_mig_lib_users_api - users datainterface api unit tests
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

"""Unit tests for mig.lib.users.api."""

import os
from typing import Any

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.peers.storage import (
    add_accepted_peers_to_client,
    add_pending_peers_to_client,
    list_peers_requested,
)
from mig.lib.users.repository import UserRepository
from mig.shared.base import client_id_dir
from tests.support import MigTestCase
from tests.support.useraccount import (
    TEST_ACCOUNT_REQUEST_EMAIL,
    TEST_EXPIRE,
    TEST_PEER_CONTACT_EMAIL,
    test_account_request,
)
from tests.support.usersupp import UserAssertMixin
from tests.support.wsgisupp import WsgiAssertMixin

TEST_PEER_CONTACT_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Organization/OU=Unit/CN=Peer Contact Full Name/"
    "emailAddress=" + TEST_PEER_CONTACT_EMAIL
)
TEST_ADMIN_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
    "emailAddress=admin@example.com"
)
TEST_NONADMIN_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
    "emailAddress=nonadmin@example.com"
)


class UsersAPITestCase(MigTestCase, WsgiAssertMixin, UserAssertMixin):
    """Common logic for users API test cases."""

    def _provide_configuration(self):
        return "testconfig"

    def before_each(self):
        # We disable the csrf check this piece of testing
        # since we only care about functionality here
        self.configuration.site_csrf_protection = "MINIMAL"
        self.configuration.admin_list = [TEST_ADMIN_CLIENT_ID]
        self._provision_test_users(
            self,
            TEST_ADMIN_CLIENT_ID,
            TEST_PEER_CONTACT_CLIENT_ID,
            TEST_NONADMIN_CLIENT_ID,
        )
        peer_contact_settings_dir = os.path.join(
            self.configuration.user_settings,
            client_id_dir(TEST_PEER_CONTACT_CLIENT_ID),
        )
        self._provision_user_peers_pending_empty(peer_contact_settings_dir)
        self._provision_user_peers_empty(peer_contact_settings_dir)
        self.fake_send_email = self.configuration.context_get(
            "notifier"
        ).send_email

    def assert_users_wsgi_request(
        self,
        endpoint: str,
        operation: str,
        mig_user_dn: str,
        **request_args: Any
    ) -> Any:
        prepared_wsgi = self.prepareWsgiAssert(
            self.configuration,
            "http://localhost/datainterface.py",
            form={
                "type": "admin__users__" + endpoint,
                "operation": operation,
                **request_args,
            },
            mig_user_dn=mig_user_dn,
        )
        return self.assertWsgiJsonResponse(prepared_wsgi)

    def assert_account_requests_wsgi_get(
        self, endpoint: str, mig_user_dn: str, **request_args: Any
    ) -> Any:
        return self.assert_users_wsgi_request(
            endpoint, "read", mig_user_dn, **request_args
        )

    def assert_users_wsgi_post(
        self, endpoint: str, mig_user_dn: str, **request_args: Any
    ) -> Any:
        return self.assert_users_wsgi_request(
            endpoint, "create", mig_user_dn, **request_args
        )


class TestPostCreate(UsersAPITestCase):
    """Unit test of POST /users/create"""

    def test_permission_denied_when_not_on_admin_list(self) -> None:
        actual = self.assert_users_wsgi_post(
            "create",
            TEST_NONADMIN_CLIENT_ID,
            accreq_ids=[],
        )
        expected = {
            "status": 403,
            "error": "you are not permitted to manage users",
            "data": {},
        }

        self.assertEqual(actual, expected)

    def test_returns_not_found_error(self) -> None:
        nonexisting_accreq_id = "tmp1234abcd"
        actual = self.assert_users_wsgi_post(
            "create",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            accreq_ids=[nonexisting_accreq_id],
        )

        expected = {
            "status": 400,
            "error": (
                "one or more errors occurred creating users, see data->errors"
            ),
            "data": {
                "errors": {nonexisting_accreq_id: "account request not found"},
                "successes": [],
            },
        }
        self.assertEqual(actual, expected)

    def test_no_account_request_ids_returns_error(self) -> None:
        actual = self.assert_users_wsgi_post(
            "create",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            accreq_ids=[],
        )

        expected = {
            "status": 400,
            "error": "no account request ids given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_invalid_account_request_ids_returns_error(self) -> None:
        actual = self.assert_users_wsgi_post(
            "create",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            accreq_ids=["invalid account request id"],
        )

        expected = {
            "status": 400,
            "error": "invalid account request id(s) given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_create_user_returns_success(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq = test_account_request()
        accreq_id = accreq_repo.save(accreq)
        add_accepted_peers_to_client(
            self.configuration,
            client_id=TEST_PEER_CONTACT_CLIENT_ID,
            peers_dict={
                accreq.distinguished_name: {
                    "expire": TEST_EXPIRE.strftime("%Y-%m-%d")
                }
            },
        )

        actual = self.assert_users_wsgi_post(
            "create",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            accreq_ids=[accreq_id],
        )

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "successes": [accreq_id],
                "errors": {},
            },
        }
        self.assertEqual(actual, expected)
