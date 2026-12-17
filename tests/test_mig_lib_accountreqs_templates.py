#
# --- BEGIN_HEADER ---
#
# test_mig_lib_accountreqs_templates - account request templates unit tests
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

"""Unit tests of mig.lib.accountreqs.templates."""

from datetime import datetime
from typing import Any

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.accountreqs.templates import (
    _account_request_template_item,
    _user_template_item,
    template_data_handler_get_accountreqs_table,
    template_data_handler_get_accountreqs_view,
    template_data_handler_get_users,
    template_data_handler_get_users_view,
)
from mig.lib.peers.storage import add_pending_peers_to_client
from mig.lib.reqinfo import RequestInfo
from mig.lib.users.repository import UserRepository
from mig.lib.users.user import User
from mig.shared.pwcrypto import make_hash, scramble_password
from tests.support import MigTestCase
from tests.support.usersupp import UserAssertMixin

TEST_NONADMIN_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/emailAddress=nonadmin@example.com"
TEST_ADMIN_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/emailAddress=admin@example.com"
TEST_PEER_CONTACT_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Peer Contact Full Name/emailAddress=peer@unit.organization.edu"

TEST_SALT = "12345678"
TEST_PASSWORD = "password"
TEST_PASSWORD_SCRAMBLE = str(scramble_password(TEST_SALT, TEST_PASSWORD))
TEST_PASSWORD_HASH = make_hash(TEST_PASSWORD)


def test_account_request(
    *, email: str = "external@example.com"
) -> AccountRequest:
    return AccountRequest(
        comment="A comment",
        country="DK",
        created=datetime(2020, 1, 1, 12, 0, 0),
        email=email,
        expire=datetime(2021, 1, 1, 12, 0, 0),
        full_name="Full Name",
        locality="Copenhagen",
        openid_names=[],
        organization="Organization",
        organizational_unit="Unit",
        path="",
        password=TEST_PASSWORD_SCRAMBLE,
        password_hash=TEST_PASSWORD_HASH,
        peers_email="peer@unit.organization.edu",
        peers_full_name="Peer Contact Full Name",
        state="NA",
        auth=["migoid"],
    )


def test_user(*, email: str = "external@example.com") -> User:
    return User(
        country="DK",
        email=email,
        created=datetime(2020, 1, 1, 12, 0, 0),
        expire=datetime(2021, 1, 1, 12, 0, 0),
        full_name="Full Name",
        locality="Copenhagen",
        openid_names=[],
        organization="Organization",
        organizational_unit="Unit",
        path="",
        password=TEST_PASSWORD_SCRAMBLE,
        password_hash=TEST_PASSWORD_HASH,
        peers_email="peer@unit.organization.edu",
        peers_full_name="Peer Contact Full Name",
        state="NA",
        roles=[],
    )


class AccountRequestsTemplatesTestCase(MigTestCase, UserAssertMixin):
    """Common setup of account requests templates test cases."""

    def _provide_configuration(self):
        return "testconfig"

    def before_each(self) -> None:
        self.configuration.admin_list = [TEST_ADMIN_CLIENT_ID]
        self._provision_test_users(
            self,
            TEST_ADMIN_CLIENT_ID,
            TEST_NONADMIN_CLIENT_ID,
            TEST_PEER_CONTACT_CLIENT_ID,
        )

    def request_info(
        self,
        route: str,
        *,
        operation: str = "read",
        client_id: str = TEST_ADMIN_CLIENT_ID,
        **request_data: Any,
    ) -> RequestInfo:
        return RequestInfo.create(
            client_id,
            operation,
            sent_type="migux_apps_accountreqs__" + route.replace("/", "__"),
            request_data=request_data,
        )


class TestDataHandlerAccountreqs(AccountRequestsTemplatesTestCase):
    """Unit tests of template_data_handler_get_accountreqs."""

    def test_no_args_returns_all_account_requests(self):
        accreq_repo = AccountRequestRepository(self.configuration)

        accreq_1 = test_account_request(email="accreq1@example.com")
        accreq_2 = test_account_request(email="accreq2@example.com")
        accreq_1_id = accreq_repo.save(accreq_1)
        accreq_2_id = accreq_repo.save(accreq_2)

        actual_resp, actual_data = template_data_handler_get_accountreqs_table(
            self.configuration, self.request_info("/accountreqs/")
        )

        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        expected_data = {
            "data": [
                _account_request_template_item(accreq_1_id, accreq_1),
                _account_request_template_item(accreq_2_id, accreq_2),
            ]
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)

    def test_returns_expected_filtered_account_request(self):
        accreq_repo = AccountRequestRepository(self.configuration)

        requested = test_account_request(email="requested@example.com")
        expected_requested = test_account_request(
            email="expected_requested@example.com"
        )
        pending = test_account_request(email="pending@example.com")

        expected_requested.comment = (
            "A comment with case insensitive potential query string: FooBarBaz"
        )
        pending.comment = "Also matches query: FooBarBaz"

        accreq_repo.save(requested)
        expected_id = accreq_repo.save(expected_requested)
        accreq_repo.save(pending)
        add_pending_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            [(pending.distinguished_name, pending.to_dict())],
        )

        actual_resp, actual_data = template_data_handler_get_accountreqs_table(
            self.configuration,
            self.request_info(
                "/accountreqs/", state="requested", query="foobarbaz"
            ),
        )

        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        expected_data = {
            "data": [
                _account_request_template_item(expected_id, expected_requested),
            ]
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_accountreqs_table(
            self.configuration,
            self.request_info(
                "/accountreqs/",
                client_id=TEST_NONADMIN_CLIENT_ID,
                state="requested",
                query="foobarbaz",
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)
    
    def test_invalid_query_string_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_accountreqs_table(
            self.configuration,
            self.request_info(
                "/accountreqs/",
                state="requested",
                query="invalid characters: \a\b",
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "invalid query",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_too_long_query_string_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_accountreqs_table(
            self.configuration,
            self.request_info(
                "/accountreqs/",
                state="requested",
                query="too long !" * 26,  # longer than 256
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "invalid query",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)


class TestDataHandlerAccountreqsView(AccountRequestsTemplatesTestCase):
    """Unit tests of template_data_handler_get_accountreqs_view."""

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_accountreqs_view(
            self.configuration,
            self.request_info(
                "/accountreqs/view",
                client_id=TEST_NONADMIN_CLIENT_ID,
                accreq_id="tmp12345678",
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_account_request_id_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_accountreqs_view(
            self.configuration,
            self.request_info(
                "/accountreqs/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                accreq_id="invalid account request id",
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "a valid account request id must be provided",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_missing_account_request_id_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_accountreqs_view(
            self.configuration,
            self.request_info(
                "/accountreqs/view",
                client_id=TEST_ADMIN_CLIENT_ID,
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "a valid account request id must be provided",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_missing_account_request_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_accountreqs_view(
            self.configuration,
            self.request_info(
                "/accountreqs/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                accreq_id="tmp12345678",
            ),
        )

        expected_resp = {
            "status": 404,
            "error": "account request not found",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_returns_expected_account_request_data(self):
        accreq_repo = AccountRequestRepository(self.configuration)

        accreq = test_account_request()
        accreq_id = accreq_repo.save(accreq)

        actual_resp, actual_data = template_data_handler_get_accountreqs_view(
            self.configuration,
            self.request_info(
                "/accountreqs/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                accreq_id=accreq_id,
            ),
        )

        expected_data = {
            "data": _account_request_template_item(accreq_id, accreq)
        }
        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)


class TestDataHandlerUsers(AccountRequestsTemplatesTestCase):
    """Unit tests of template_data_handler_get_users."""

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_users(
            self.configuration,
            self.request_info(
                "/accountreqs/users/",
                client_id=TEST_NONADMIN_CLIENT_ID,
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_returns_expected_users(self):
        user_repo = UserRepository(self.configuration)

        actual_resp, actual_data = template_data_handler_get_users(
            self.configuration,
            self.request_info(
                "/accountreqs/users/",
                client_id=TEST_ADMIN_CLIENT_ID,
            ),
        )

        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        expected_data = {
            "data": [
                _user_template_item(user)
                for user in user_repo.read_all().values()
            ]
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)


class TestDataHandlerUsersView(AccountRequestsTemplatesTestCase):
    """Unit tests of template_data_handler_get_users_view."""

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_NONADMIN_CLIENT_ID,
                unique_id="a" * 64,
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_user_unique_id_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                user_unique_id="invalid user_unique_id",
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "user_unique_id must be valid",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_user_dn_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                user_dn="invalid user_dn invalid char: #",
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "user_dn must be valid",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_missing_identifier_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_ADMIN_CLIENT_ID,
            ),
        )

        expected_resp = {
            "status": 400,
            "error": "you must specify either user_dn or user_unique_id",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_missing_user_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                user_unique_id="a" * 64,
            ),
        )

        expected_resp = {
            "status": 404,
            "error": "user not found",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_returns_expected_user_data(self):
        user_repo = UserRepository(self.configuration)

        user = test_user()
        user_repo.save(user)

        actual_resp, actual_data = template_data_handler_get_users_view(
            self.configuration,
            self.request_info(
                "/accountreqs/users/view",
                client_id=TEST_ADMIN_CLIENT_ID,
                user_dn=user.distinguished_name,
            ),
        )

        expected_data = {"data": _user_template_item(user)}
        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)
