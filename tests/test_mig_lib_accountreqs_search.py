#
# --- BEGIN_HEADER ---
#
# test_mig_lib_accountreqs_repository - account request search unit tests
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

"""Unit tests of mig.lib.accountreqs.search."""

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.accountreqs.account_request import AccountRequest
from mig.lib.accountreqs.search import (
    AccountRequestState,
    search_account_requests,
)
from mig.lib.peers.storage import (
    add_accepted_peers_to_client,
    add_pending_peers_to_client,
)
from mig.lib.users.repository import UserRepository
from tests.support import MigTestCase
from tests.support.useraccount import test_account_request
from tests.support.usersupp import UserAssertMixin
from tests.test_mig_lib_accountreqs_api import TEST_PEER_CONTACT_CLIENT_ID


class TestSearchAccountRequests(MigTestCase, UserAssertMixin):
    """Unit tests of search_account_requests."""

    def _provide_configuration(self) -> str:
        return "testconfig"

    def before_each(self) -> None:
        self._provision_test_users(
            self,
            TEST_PEER_CONTACT_CLIENT_ID,
        )

    def test_query_excludes_nonmatching(self) -> None:
        user_repo = UserRepository(self.configuration)
        accreq_repo = AccountRequestRepository(self.configuration)

        matching_accreq = test_account_request()
        _ = accreq_repo.save(matching_accreq)

        nonmatching_accreq = test_account_request(email="another@example.com")
        nonmatching_accreq_id = accreq_repo.save(nonmatching_accreq)

        actual = search_account_requests(
            self.configuration,
            user_repo,
            accreq_repo,
            query=matching_accreq.email,
        )

        self.assertNotIn((nonmatching_accreq_id, nonmatching_accreq), actual)

    def test_query_includes_email_match(self) -> None:
        user_repo = UserRepository(self.configuration)
        accreq_repo = AccountRequestRepository(self.configuration)

        matching_accreq = test_account_request()
        matching_accreq_id = accreq_repo.save(matching_accreq)

        nonmatching_accreq = test_account_request(email="another@example.com")
        nonmatching_accreq_id = accreq_repo.save(nonmatching_accreq)

        actual = search_account_requests(
            self.configuration,
            user_repo,
            accreq_repo,
            query=matching_accreq.email,
        )

        self.assertIn((matching_accreq_id, matching_accreq), actual)
        self.assertNotIn((nonmatching_accreq_id, nonmatching_accreq), actual)

    def test_query_includes_multiple_email_matches(self) -> None:
        user_repo = UserRepository(self.configuration)
        accreq_repo = AccountRequestRepository(self.configuration)

        accreq1 = test_account_request()
        accreq1_id = accreq_repo.save(accreq1)
        accreq2 = test_account_request(email="another@example.com")
        accreq2_id = accreq_repo.save(accreq2)

        actual = search_account_requests(
            self.configuration,
            user_repo,
            accreq_repo,
            query="@example.com",
        )

        self.assertIn((accreq1_id, accreq1), actual)
        self.assertIn((accreq2_id, accreq2), actual)

    def test_query_includes_full_name_match(self) -> None:
        user_repo = UserRepository(self.configuration)
        accreq_repo = AccountRequestRepository(self.configuration)

        matching_accreq = test_account_request(full_name="Matching Account")
        matching_accreq_id = accreq_repo.save(matching_accreq)

        nonmatching_accreq = test_account_request(full_name="Another Account")
        nonmatching_accreq_id = accreq_repo.save(nonmatching_accreq)

        actual = search_account_requests(
            self.configuration,
            user_repo,
            accreq_repo,
            query="Matching",
        )

        self.assertIn((matching_accreq_id, matching_accreq), actual)
        self.assertNotIn((nonmatching_accreq_id, nonmatching_accreq), actual)

    def test_state_returns_only_specified(self) -> None:
        user_repo = UserRepository(self.configuration)
        accreq_repo = AccountRequestRepository(self.configuration)

        requested_accreq = test_account_request(full_name="Requested")
        requested_accreq_id = accreq_repo.save(requested_accreq)

        pending_accreq = test_account_request(full_name="Pending")
        pending_accreq_id = accreq_repo.save(pending_accreq)
        add_pending_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            [(pending_accreq.distinguished_name, pending_accreq.to_dict())],
        )

        accepted_accreq = test_account_request(full_name="Accepted")
        accepted_accreq_id = accreq_repo.save(accepted_accreq)
        add_accepted_peers_to_client(
            self.configuration,
            TEST_PEER_CONTACT_CLIENT_ID,
            {accepted_accreq.distinguished_name: accepted_accreq.to_dict()},
        )

        invalid_peer_contact_accreq = test_account_request(
            full_name="Invalid Peer Contact",
            peers_email="invalid_peer_email@example.com",
        )
        invalid_peer_contact_accreq_id = accreq_repo.save(
            invalid_peer_contact_accreq
        )

        with self.subTest("requested"):
            actual = search_account_requests(
                self.configuration,
                user_repo,
                accreq_repo,
                state=AccountRequestState.REQUESTED,
            )

            self.assertIn((requested_accreq_id, requested_accreq), actual)
            self.assertNotIn((pending_accreq_id, pending_accreq), actual)
            self.assertNotIn((accepted_accreq_id, accepted_accreq), actual)
            self.assertNotIn(
                (invalid_peer_contact_accreq_id, invalid_peer_contact_accreq),
                actual,
            )

        with self.subTest("pending"):
            actual = search_account_requests(
                self.configuration,
                user_repo,
                accreq_repo,
                state=AccountRequestState.PENDING,
            )

            self.assertNotIn((requested_accreq_id, requested_accreq), actual)
            self.assertIn((pending_accreq_id, pending_accreq), actual)
            self.assertNotIn((accepted_accreq_id, accepted_accreq), actual)
            self.assertNotIn(
                (invalid_peer_contact_accreq_id, invalid_peer_contact_accreq),
                actual,
            )

        with self.subTest("accepted"):
            actual = search_account_requests(
                self.configuration,
                user_repo,
                accreq_repo,
                state=AccountRequestState.ACCEPTED,
            )

            self.assertNotIn((requested_accreq_id, requested_accreq), actual)
            self.assertNotIn((pending_accreq_id, pending_accreq), actual)
            self.assertIn((accepted_accreq_id, accepted_accreq), actual)
            self.assertNotIn(
                (invalid_peer_contact_accreq_id, invalid_peer_contact_accreq),
                actual,
            )

        with self.subTest("invalid peer contact"):
            actual = search_account_requests(
                self.configuration,
                user_repo,
                accreq_repo,
                state=AccountRequestState.INVALID_PEER_CONTACT,
            )

            self.assertNotIn((requested_accreq_id, requested_accreq), actual)
            self.assertNotIn((pending_accreq_id, pending_accreq), actual)
            self.assertNotIn((accepted_accreq_id, accepted_accreq), actual)
            self.assertIn(
                (invalid_peer_contact_accreq_id, invalid_peer_contact_accreq),
                actual,
            )
