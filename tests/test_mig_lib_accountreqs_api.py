#
# --- BEGIN_HEADER ---
#
# test_mig_lib_accountreqs_api - account requests datainterface api unit tests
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

"""Unit tests for mig.lib.accountreqs.api."""

from datetime import datetime
from typing import Any

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.accountreqs.reject import (
    REJECT_EMAIL_MESSAGE,
    REJECT_EMAIL_SUBJECT,
)
from mig.lib.peers.storage import (
    add_accepted_peers_to_client,
    add_pending_peers_to_client,
    list_peers_requested,
)
from mig.shared.pwcrypto import make_hash, scramble_password
from tests.support import MigTestCase
from tests.support.useraccount import (
    TEST_ACCOUNT_REQUEST_EMAIL,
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


class AccountRequestAPITestCase(MigTestCase, WsgiAssertMixin, UserAssertMixin):
    """Common logic for account request API test cases."""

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
        self.fake_send_email = self.configuration.context_get(
            "notifier"
        ).send_email

    def assert_account_request_wsgi_request(
        self, type: str, operation: str, mig_user_dn: str, **request_args: Any
    ) -> Any:
        prepared_wsgi = self.prepareWsgiAssert(
            self.configuration,
            "http://localhost/datainterface.py",
            form={
                "type": "accountreqs__" + type,
                "operation": operation,
                **request_args,
            },
            mig_user_dn=mig_user_dn,
        )
        return self.assertWsgiJsonResponse(prepared_wsgi)

    def assert_account_request_wsgi_get(
        self, type: str, mig_user_dn: str, **request_args: Any
    ) -> Any:
        return self.assert_account_request_wsgi_request(
            type, "read", mig_user_dn, **request_args
        )

    def assert_account_request_wsgi_post(
        self, type: str, mig_user_dn: str, **request_args: Any
    ) -> Any:
        return self.assert_account_request_wsgi_request(
            type, "create", mig_user_dn, **request_args
        )


class TestPostForward(AccountRequestAPITestCase):
    """Unit test of POST /forward"""

    def test_permission_denied_when_not_on_admin_list(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "forward", TEST_NONADMIN_CLIENT_ID, account_request_ids=[]
        )
        expected = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "data": {},
        }

        self.assertEqual(actual, expected)

    def test_returns_not_found_error(self) -> None:
        nonexisting_accreq_id = "tmp1234abcd"
        actual = self.assert_account_request_wsgi_post(
            "forward",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[nonexisting_accreq_id],
        )

        expected = {
            "status": 400,
            "error": (
                "one or more errors occurred forwarding account requests, see "
                "data->errors"
            ),
            "data": {
                "errors": {nonexisting_accreq_id: "account request not found"},
                "successes": [],
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_success(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_forward = test_account_request()
        accreq_id = accreq_repo.save(accreq_forward)

        actual = self.assert_account_request_wsgi_post(
            "forward", TEST_ADMIN_CLIENT_ID, account_request_ids=[accreq_id]
        )

        expected = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        self.assertEqual(actual, expected)

    def test_invalid_peer_returns_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_forward = test_account_request()
        accreq_forward.peers_email = "invalid_peer@unit.organization.edu"
        accreq_id = accreq_repo.save(accreq_forward)

        actual = self.assert_account_request_wsgi_post(
            "forward", TEST_ADMIN_CLIENT_ID, account_request_ids=[accreq_id]
        )

        expected = {
            "status": 400,
            "error": (
                "one or more errors occurred forwarding account requests, see "
                "data->errors"
            ),
            "data": {
                "errors": {accreq_id: "no valid peer contact found"},
                "successes": [],
            },
        }
        self.assertEqual(actual, expected)

    def test_adds_pending_peer_to_peer_contact(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_forward = test_account_request()
        accreq_id = accreq_repo.save(accreq_forward)

        actual_response = self.assert_account_request_wsgi_post(
            "forward", TEST_ADMIN_CLIENT_ID, account_request_ids=[accreq_id]
        )
        actual_requested = list_peers_requested(
            self.configuration, TEST_PEER_CONTACT_CLIENT_ID
        )

        expected_requested = [accreq_forward.to_dict()]
        expected_response = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        self.assertEqual(actual_response, expected_response)
        self.assertEqual(actual_requested, expected_requested)

    def test_invalid_account_requests_id_gets_rejected(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "forward",
            TEST_ADMIN_CLIENT_ID,
            account_request_ids=["invalid/account/request"],
        )

        expected = {
            "status": 400,
            "error": "invalid account request id(s) given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_no_account_requests_returns_error(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "forward",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[],
        )

        expected = {
            "status": 400,
            "error": "no account request ids given",
            "data": {},
        }
        self.assertEqual(actual, expected)


class TestPostReject(AccountRequestAPITestCase, WsgiAssertMixin):
    """Unit tests of POST /reject"""

    def test_permission_denied_when_not_on_admin_list(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "reject", mig_user_dn=TEST_NONADMIN_CLIENT_ID
        )
        expected = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "data": {},
        }

        self.assertEqual(actual, expected)

    def test_returns_not_found_error(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        # add an account request, so the "database" is not empty
        _ = accreq_repo.save(accreq_reject)

        nonexisting_accreq_id = "tmp1234abcd"

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[nonexisting_accreq_id],
        )

        expected = {
            "status": 400,
            "error": "one or more errors occurred rejecting account requests",
            "data": {
                "errors": {nonexisting_accreq_id: "account request not found"},
                "successes": [],
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_success(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
        )

        expected = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        self.assertEqual(actual, expected)
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(TEST_ACCOUNT_REQUEST_EMAIL)
        )
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(TEST_PEER_CONTACT_EMAIL)
        )
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(
                self.configuration.admin_email
            )
        )

    def test_removes_account_request(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual_response = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
        )
        actual_read = accreq_repo.read_all()

        expected_response = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        expected_read = []
        self.assertEqual(actual_response, expected_response)
        self.assertEqual(actual_read, expected_read)
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(TEST_ACCOUNT_REQUEST_EMAIL)
        )
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(TEST_PEER_CONTACT_EMAIL)
        )
        self.assertTrue(
            self.fake_send_email.email_was_sent_to(
                self.configuration.admin_email
            )
        )

    def test_sends_expected_emails_with_given_reason(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
            reject_reason="Reason to reject.",
        )
        expected = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        self.assertEqual(actual, expected)

        self.assertTrue(self.fake_send_email.called_times(3))
        expected_recipient_by_call = [
            TEST_PEER_CONTACT_EMAIL,
            TEST_ACCOUNT_REQUEST_EMAIL,
            self.configuration.admin_email,
        ]
        expected_subject = REJECT_EMAIL_SUBJECT.format(
            short_title=self.configuration.short_title,
            auth_name=accreq_reject.auth_name,
            accreq_full_name=accreq_reject.full_name,
        )
        expected_message = REJECT_EMAIL_MESSAGE.format(
            reason="Reason to reject.",
            accreq_id=accreq_id,
            **accreq_reject.to_dict() | {"created": "2020-01-01 12:00:00"}
        )

        for call_index in range(3):
            send_mail_args, send_mail_kwargs = self.fake_send_email.calls[
                call_index
            ]
            expected_send_mail_args = (
                expected_recipient_by_call[call_index],
                expected_subject,
                expected_message,
            )
            expected_send_mail_kwargs = {
                "files": [],
                "custom_sender": None,
            }
            self.assertEqual(send_mail_args, expected_send_mail_args)
            self.assertEqual(send_mail_kwargs, expected_send_mail_kwargs)

    def test_sends_expected_email_with_no_given_reason(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
        )
        expected = {
            "status": 200,
            "error": None,
            "data": {"errors": {}, "successes": [accreq_id]},
        }
        self.assertEqual(actual, expected)

        self.assertTrue(self.fake_send_email.called_times(3))
        expected_recipient_by_call = [
            TEST_PEER_CONTACT_EMAIL,
            TEST_ACCOUNT_REQUEST_EMAIL,
            self.configuration.admin_email,
        ]
        expected_subject = REJECT_EMAIL_SUBJECT.format(
            short_title=self.configuration.short_title,
            auth_name=accreq_reject.auth_name,
            accreq_full_name=accreq_reject.full_name,
        )
        expected_message = REJECT_EMAIL_MESSAGE.format(
            reason="No reason given.",
            accreq_id=accreq_id,
            **accreq_reject.to_dict() | {"created": "2020-01-01 12:00:00"}
        )

        for call_index in range(3):
            send_mail_args, send_mail_kwargs = self.fake_send_email.calls[
                call_index
            ]
            expected_send_mail_args = (
                expected_recipient_by_call[call_index],
                expected_subject,
                expected_message,
            )
            expected_send_mail_kwargs = {
                "files": [],
                "custom_sender": None,
            }
            self.assertEqual(send_mail_args, expected_send_mail_args)
            self.assertEqual(send_mail_kwargs, expected_send_mail_kwargs)

    def test_invalid_reject_reason(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
            reject_reason="reject reason with invalid characters \a\f\r",
        )
        expected = {
            "status": 400,
            "error": "invalid reject reason given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_too_long_reject_reason(self) -> None:
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_reject = test_account_request()
        accreq_id = accreq_repo.save(accreq_reject)

        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[accreq_id],
            reject_reason="too long reject reason: " + "a" * 4096,
        )
        expected = {
            "status": 400,
            "error": "invalid reject reason given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_invalid_account_requests_id_gets_rejected(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "reject",
            TEST_ADMIN_CLIENT_ID,
            account_request_ids=["invalid/account/request"],
        )

        expected = {
            "status": 400,
            "error": "invalid account request id(s) given",
            "data": {},
        }
        self.assertEqual(actual, expected)

    def test_no_account_requests_returns_error(self) -> None:
        actual = self.assert_account_request_wsgi_post(
            "reject",
            mig_user_dn=TEST_ADMIN_CLIENT_ID,
            account_request_ids=[],
        )
        expected = {
            "status": 400,
            "error": "no account request ids given",
            "data": {},
        }
        self.assertEqual(actual, expected)


class TestGetSummary(AccountRequestAPITestCase, WsgiAssertMixin):
    """Unit test of GET /summary"""

    def _request_wsgi_get_summary(
        self, mig_user_dn: str = TEST_ADMIN_CLIENT_ID
    ) -> Any:
        request_body = {
            "type": "accountreqs__summary",
            "operation": "read",
        }
        prepared_wsgi = self.prepareWsgiAssert(
            self.configuration,
            "http://localhost/datainterface.py",
            form=request_body,
            mig_user_dn=mig_user_dn,
        )
        return self.assertWsgiJsonResponse(prepared_wsgi)

    def test_permission_denied_when_not_on_admin_list(self) -> None:
        actual = self._request_wsgi_get_summary(
            mig_user_dn=TEST_NONADMIN_CLIENT_ID
        )
        expected = {
            "status": 403,
            "error": "you are not permitted to manage account requests",
            "data": {},
        }

        self.assertEqual(actual, expected)

    def test_returns_all_zeroes_if_no_account_requests_created(self):
        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 0,
                    "requested": 0,
                    "peer_pending": 0,
                    "peer_accepted": 0,
                    "total": 0,
                },
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_invalid_peer_contact(self):
        accreq_repo = AccountRequestRepository(self.configuration)
        accreq_peer_contact_invalid = test_account_request(
            email="peer_contact_invalid@example.com",
            peers_email="invalid-peer-email@example.com",
        )
        accreq_repo.save(accreq_peer_contact_invalid)

        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 1,
                    "requested": 0,
                    "peer_pending": 0,
                    "peer_accepted": 0,
                    "total": 1,
                },
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_requested(self):
        accreq_repo = AccountRequestRepository(self.configuration)
        # create an account request that should be left as requested
        accreq_requested = test_account_request(
            email="accreq_requested@example.com"
        )
        accreq_repo.save(accreq_requested)

        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 0,
                    "requested": 1,
                    "peer_pending": 0,
                    "peer_accepted": 0,
                    "total": 1,
                }
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_peer_pending(self):
        accreq_repo = AccountRequestRepository(self.configuration)
        # create an account request that should be set as peer pending
        accreq_peer_pending = test_account_request(
            email="peer_pending@example.com"
        )
        accreq_repo.save(accreq_peer_pending)
        add_pending_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            [
                (
                    accreq_peer_pending.distinguished_name,
                    accreq_peer_pending.to_dict(),
                )
            ],
        )

        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 0,
                    "requested": 0,
                    "peer_pending": 1,
                    "peer_accepted": 0,
                    "total": 1,
                }
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_peer_accepted(self):
        accreq_repo = AccountRequestRepository(self.configuration)
        # create an account request that should be set as peer accepted
        accreq_peer_accepted = test_account_request(
            email="accreq_peer_accepted@example.com"
        )
        accreq_repo.save(accreq_peer_accepted)
        add_accepted_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            {
                accreq_peer_accepted.distinguished_name: accreq_peer_accepted.to_dict()
            },
        )

        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 0,
                    "requested": 0,
                    "peer_pending": 0,
                    "peer_accepted": 1,
                    "total": 1,
                }
            },
        }
        self.assertEqual(actual, expected)

    def test_returns_expected_total(self):
        accreq_repo = AccountRequestRepository(self.configuration)

        # create an account request with an invalid peer contact
        accreq_peer_contact_invalid = test_account_request(
            email="peer_contact_invalid@example.com",
            peers_email="invalid-peer-email@example.com",
        )
        accreq_repo.save(accreq_peer_contact_invalid)

        # create an account request that should be left as requested
        accreq_requested = test_account_request(
            email="accreq_requested@example.com"
        )
        accreq_repo.save(accreq_requested)

        # create an account request that should be set as peer pending
        accreq_peer_pending = test_account_request(
            email="peer_pending@example.com"
        )
        accreq_repo.save(accreq_peer_pending)
        add_pending_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            [
                (
                    accreq_peer_pending.distinguished_name,
                    accreq_peer_pending.to_dict(),
                )
            ],
        )

        # create an account request that should be set as peer accepted
        accreq_peer_accepted = test_account_request(
            email="accreq_peer_accepted@example.com"
        )
        accreq_repo.save(accreq_peer_accepted)
        add_accepted_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            {
                accreq_peer_accepted.distinguished_name: accreq_peer_accepted.to_dict()
            },
        )

        actual = self._request_wsgi_get_summary()

        expected = {
            "status": 200,
            "error": None,
            "data": {
                "summary": {
                    "invalid_peer_contact": 1,
                    "requested": 1,
                    "peer_pending": 1,
                    "peer_accepted": 1,
                    "total": 4,
                }
            },
        }
        self.assertEqual(actual, expected)
