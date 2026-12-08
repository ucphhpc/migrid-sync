#
# --- BEGIN_HEADER ---
#
# test_mig_lib_accountreqs_repository - account request repository unit tests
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

"""Unit tests of mig.lib.accountreqs.repository."""

import os
from datetime import datetime

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.shared.pwcrypto import make_hash, scramble_password
from mig.shared.serial import load
from tests.support import MigTestCase

TEST_SALT = "12345678"
TEST_PASSWORD = "password"
TEST_PASSWORD_SCRAMBLE = str(scramble_password(TEST_SALT, TEST_PASSWORD))
TEST_PASSWORD_HASH = make_hash(TEST_PASSWORD)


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
        peers_email="peer@unit.organization.edu",
        peers_full_name="Peer Contact Full Name",
        state="NA",
        auth=["migoid"],
    )


class AccountRequestRepositoryTestCase(MigTestCase):
    """Common functionality for account request repository test case classes."""

    def _provide_configuration(self):
        return "testconfig"

    def before_each(self) -> None:
        os.mkdir(self.configuration.user_pending)

    def _path(self, accreq_id: str) -> str:
        """Returns the path of an account request file."""
        return os.path.join(self.configuration.user_pending, accreq_id)


class TestSave(AccountRequestRepositoryTestCase):
    """Unit test of AccountRequestRepository.save."""

    def test_creates_file_at_expected_path(self) -> None:
        repository = AccountRequestRepository(self.configuration)

        accreq = test_account_request()
        actual_id = repository.save(accreq)
        actual_path = self._path(actual_id)

        self.assertPathWithin(actual_path, self.configuration.user_pending)
        self.assertFileExists(actual_path)

    def test_creates_file_with_expected_pickled_content(self) -> None:
        repository = AccountRequestRepository(self.configuration)

        accreq = test_account_request()
        actual_id = repository.save(accreq)
        actual_path = self._path(actual_id)

        self.assertFileExists(actual_path)
        actual_loaded_content = load(actual_path)
        self.assertEqual(actual_loaded_content, accreq.to_dict())


class TestRemove(AccountRequestRepositoryTestCase):
    """Unit test of AccountRequestRepository.remove."""

    def test_raises_exception_for_nonexisting(self) -> None:
        repository = AccountRequestRepository(self.configuration)
        with self.assertRaises(FileNotFoundError):
            repository.remove("nonexisting-id")

    def test_removes_saved_account_request(self) -> None:
        repository = AccountRequestRepository(self.configuration)
        accreq = test_account_request()
        actual_id = repository.save(accreq)
        actual_path = self._path(actual_id)

        repository.remove(actual_id)

        self.assertFileNotExist(actual_path)

    def test_not_idempotent(self) -> None:
        repository = AccountRequestRepository(self.configuration)
        accreq = test_account_request()
        actual_id = repository.save(accreq)

        repository.remove(actual_id)
        with self.assertRaises(FileNotFoundError):
            repository.remove(actual_id)


class TestRead(AccountRequestRepositoryTestCase):
    """Unit test of AccountRequestRepository.read."""

    def test_returns_expected_saved_account_request(self) -> None:
        repository = AccountRequestRepository(self.configuration)
        expected = test_account_request()
        accreq_id: str = repository.save(expected)

        actual = repository.read(accreq_id)

        self.assertEqual(actual, expected)

    def test_returns_none_for_non_existing_id(self) -> None:
        repository = AccountRequestRepository(self.configuration)

        actual = repository.read("non-existing-id")

        self.assertIsNone(actual)


class TestReadAll(AccountRequestRepositoryTestCase):
    """Unit test of AccountRequestRepository.read_all."""

    def test_return_empty_list_if_no_account_requests(self) -> None:
        repository = AccountRequestRepository(self.configuration)

        actual = repository.read_all()

        self.assertEqual(actual, [])

    def test_returns_saved_account_requests(self) -> None:
        repository = AccountRequestRepository(self.configuration)

        # prepare some account requests
        expected = []
        for i in range(3):
            accreq = test_account_request()
            accreq.email = "external{}@example.com".format(i + 1)
            accreq_id = repository.save(accreq)
            expected.append((accreq_id, accreq))

        actual = repository.read_all()
        self.assertEqual(sorted(actual, key=lambda req: req[1].email), expected)
