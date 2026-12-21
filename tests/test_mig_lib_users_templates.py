#
# --- BEGIN_HEADER ---
#
# test_mig_lib_users_templates - user templates unit tests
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

"""Unit tests of mig.lib.users.templates."""

from typing import Any

from mig.lib.reqinfo import RequestInfo
from mig.lib.users.repository import UserRepository
from mig.lib.users.templates import (
    _user_template_item,
    template_data_handler_get_users_popup,
    template_data_handler_get_users_table,
)
from mig.lib.users.user import User
from mig.shared.base import distinguished_name_to_user
from tests.support import MigTestCase
from tests.support.useraccount import test_user
from tests.support.usersupp import UserAssertMixin

TEST_NONADMIN_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/emailAddress=nonadmin@example.com"
TEST_ADMIN_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Test User/emailAddress=admin@example.com"
TEST_PEER_CONTACT_CLIENT_ID = "/C=DK/ST=NA/L=NA/O=Test Org/OU=NA/CN=Peer Contact Full Name/emailAddress=peer@unit.organization.edu"


class UsersTemplatesTestCase(MigTestCase, UserAssertMixin):
    """Common setup of users templates test cases."""

    def _provide_configuration(self):
        return "testconfig"

    def request_info(
        self,
        endpoint: str,
        *,
        operation: str = "read",
        client_id: str = TEST_ADMIN_CLIENT_ID,
        **request_data: Any,
    ) -> RequestInfo:
        return RequestInfo.create(
            client_id,
            operation,
            sent_type="migux_apps_admin__users__" + endpoint,
            request_data=request_data,
        )


class TestDataHandlerUsersTable(UsersTemplatesTestCase):
    """Unit tests of template_data_handler_get_users_table."""

    _TEST_PROVISION_DNS = [
        TEST_ADMIN_CLIENT_ID,
        TEST_NONADMIN_CLIENT_ID,
        TEST_PEER_CONTACT_CLIENT_ID,
        *[
            test_user(email="user{}@example.com".format(i)).distinguished_name
            for i in range(10)
        ],
    ]

    def before_each(self) -> None:
        self.configuration.admin_list = [TEST_ADMIN_CLIENT_ID]
        self._provision_test_users(
            self,
            *self._TEST_PROVISION_DNS,
        )

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_NONADMIN_CLIENT_ID,
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage users",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_returns_expected_users_with_default_limit_and_offset(self):
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
            ),
        )

        sorted_user_dicts = [
            distinguished_name_to_user(dn)
            for dn in sorted(self._TEST_PROVISION_DNS)
        ]
        expected_users = [
            User.from_dict(user_dict) for user_dict in sorted_user_dicts[0:10]
        ]
        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        expected_data = {
            "data": [
                _user_template_item(user) for user in expected_users if user
            ]
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)

    def test_returns_expected_users_with_specified_limit_and_offset(self):
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
                offset="4",
                limit="5",
            ),
        )

        sorted_user_dicts = [
            distinguished_name_to_user(dn)
            for dn in sorted(self._TEST_PROVISION_DNS)
        ]
        expected_users = [
            User.from_dict(user_dict) for user_dict in sorted_user_dicts[4:9]
        ]
        expected_resp = {
            "status": 200,
            "error": None,
            "message": None,
        }
        expected_data = {
            "data": [
                _user_template_item(user) for user in expected_users if user
            ]
        }
        self.assertEqual(actual_resp, expected_resp)
        self.assertEqual(actual_data, expected_data)

    def test_invalid_offset_value_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
                offset="-10",
            ),
        )
        expected_resp = {
            "status": 400,
            "error": "offset must be an integer greater than or equal to 0",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_offset_type_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
                offset="abc",
            ),
        )
        expected_resp = {
            "status": 400,
            "error": "offset must be an integer greater than or equal to 0",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_limit_value_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
                limit="-10",
            ),
        )
        expected_resp = {
            "status": 400,
            "error": "limit must be an integer greater than or equal to 0",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_limit_type_returns_error(self) -> None:
        actual_resp, actual_data = template_data_handler_get_users_table(
            self.configuration,
            self.request_info(
                "",
                client_id=TEST_ADMIN_CLIENT_ID,
                limit="abc",
            ),
        )
        expected_resp = {
            "status": 400,
            "error": "limit must be an integer greater than or equal to 0",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)


class TestDataHandlerUsersPopup(UsersTemplatesTestCase):
    """Unit tests of template_data_handler_get_users_popup."""

    def before_each(self) -> None:
        self.configuration.admin_list = [TEST_ADMIN_CLIENT_ID]
        self._provision_test_users(
            self,
            TEST_ADMIN_CLIENT_ID,
            TEST_NONADMIN_CLIENT_ID,
            TEST_PEER_CONTACT_CLIENT_ID,
        )

    def test_nonadmin_returns_permission_denied(self):
        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
                client_id=TEST_NONADMIN_CLIENT_ID,
                unique_id="a" * 64,
            ),
        )

        expected_resp = {
            "status": 403,
            "error": "you are not permitted to manage users",
            "message": None,
        }
        self.assertEqual(actual_data, {})
        self.assertEqual(actual_resp, expected_resp)

    def test_invalid_user_unique_id_returns_error(self):
        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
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
        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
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
        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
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
        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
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

        actual_resp, actual_data = template_data_handler_get_users_popup(
            self.configuration,
            self.request_info(
                "popup",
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
