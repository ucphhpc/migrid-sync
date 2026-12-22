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

from typing import Any
from unittest.mock import Mock, patch

from tests.support import MigTestCase
from tests.support.usersupp import UserAssertMixin
from tests.support.wsgisupp import WsgiAssertMixin

TEST_ADMIN_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
    "emailAddress=admin@example.com"
)
TEST_NONADMIN_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
    "emailAddress=nonadmin@example.com"
)
TEST_USER_CLIENT_ID = (
    "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
    "emailAddress=user@example.com"
)


class UsersAPITestCase(MigTestCase, WsgiAssertMixin, UserAssertMixin):
    """Common logic for user API test cases."""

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
            TEST_NONADMIN_CLIENT_ID,
            TEST_USER_CLIENT_ID,
        )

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

    def assert_users_wsgi_get(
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


class TestGetSummary(UsersAPITestCase):
    """Unit test of GET /users/summary"""

    def test_returns_expected_total(self) -> None:
        actual = self.assert_users_wsgi_get("summary", TEST_ADMIN_CLIENT_ID)
        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "total": 3,
                },
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_not_permitted(self) -> None:
        actual = self.assert_users_wsgi_get("summary", TEST_NONADMIN_CLIENT_ID)
        expected = {
            "status": 403,
            "error": "you are not permitted to manage users",
            "data": {},
        }
        self.assertEqual(actual, expected)


class TestPostResetTwofactorKey(UsersAPITestCase):
    """Unit test of POST /users/reset_twofactor_key"""

    def test_returns_200(self) -> None:
        actual = self.assert_users_wsgi_post(
            "reset_twofactor_key",
            TEST_ADMIN_CLIENT_ID,
            user_dn=TEST_USER_CLIENT_ID,
        )
        expected = {
            "status": 200,
            "error": None,
            "data": {},
        }
        self.assertEqual(actual, expected)

    @patch("mig.lib.users.api.reset_twofactor_key")
    def test_returns_error(self, reset_twofactor_key_mock: Mock) -> None:
        reset_twofactor_key_mock.return_value = False

        actual = self.assert_users_wsgi_post(
            "reset_twofactor_key",
            TEST_ADMIN_CLIENT_ID,
            user_dn=TEST_USER_CLIENT_ID,
        )
        expected = {
            "status": 500,
            "error": "error occurred resetting two-factor authentication key"
            " for {}".format(TEST_USER_CLIENT_ID),
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_returns_not_permitted(self) -> None:
        actual = self.assert_users_wsgi_post(
            "reset_twofactor_key",
            TEST_NONADMIN_CLIENT_ID,
            user_dn=TEST_USER_CLIENT_ID,
        )
        expected = {
            "status": 403,
            "error": "you are not permitted to manage users",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_returns_error_for_invalid_user_dn(self) -> None:
        actual = self.assert_users_wsgi_post(
            "reset_twofactor_key", TEST_ADMIN_CLIENT_ID, user_dn=""
        )
        expected = {
            "status": 400,
            "error": "user_dn must be a valid x509 distinguished name",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_returns_error_for_nonexisting_user_dn(self) -> None:
        nonexisting_user_dn = (
            "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/"
            "emailAddress=nonexisting@example.com"
        )
        actual = self.assert_users_wsgi_post(
            "reset_twofactor_key",
            TEST_ADMIN_CLIENT_ID,
            user_dn=nonexisting_user_dn,
        )
        expected = {
            "status": 404,
            "error": "user not found",
            "data": {},
        }
        self.assertEqual(actual, expected)
