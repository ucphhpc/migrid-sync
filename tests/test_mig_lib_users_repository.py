#
# --- BEGIN_HEADER ---
#
# test_mig_lib_users_repository - user repository unit tests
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

"""Unit tests for mig.lib.users.repository."""

import fcntl
import os

from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.lib.users.user import User
from mig.shared.defaults import user_db_filename
from mig.shared.serial import dump
from tests.support import MigTestCase
from tests.support.useraccount import test_user


class UserRepositoryTestCase(MigTestCase):
    """Common functionality for account request repository test case classes."""

    def _provide_configuration(self):
        return "testconfig"

    def before_each(self) -> None:
        os.mkdir(self.configuration.user_db_home)
        dump({}, self._db_path)

    @property
    def _db_path(self) -> str:
        """Returns the path of the user DB file"""
        return os.path.join(self.configuration.user_db_home, user_db_filename)


class TestUserReadByDN(UserRepositoryTestCase):
    """Unit tests for UserRepository.read_by_dn."""

    def test_returns_expected_user(self) -> None:
        repo = UserRepository(self.configuration)
        expected = test_user()
        repo.save(expected)

        actual = repo.read_by_dn(expected.distinguished_name)

        self.assertEqual(actual, expected)

    def test_returns_none_with_nonexisting_dn(self) -> None:
        repo = UserRepository(self.configuration)
        user = test_user()
        repo.save(user)

        nonexisting_dn = test_user(
            email="nonexisting@example.com"
        ).distinguished_name

        actual = repo.read_by_dn(nonexisting_dn)

        self.assertIsNone(actual)


class TestUserReadByUniqueID(UserRepositoryTestCase):
    """Unit tests for UserRepository.read_by_dn."""

    def test_returns_expected_user(self) -> None:
        repo = UserRepository(self.configuration)
        expected = test_user()
        expected.unique_id = "a" * 64
        repo.save(expected)

        actual = repo.read_by_unique_id(expected.unique_id)

        self.assertEqual(actual, expected)

    def test_returns_none_with_nonexisting_unique_id(self) -> None:
        repo = UserRepository(self.configuration)
        user = test_user()
        user.unique_id = "a" * 64
        repo.save(user)

        actual = repo.read_by_unique_id("b" * 64)

        self.assertIsNone(actual)


class TestReadAll(UserRepositoryTestCase):
    """Unit tests for UserRepository.read_all."""

    def test_returns_all_saved_users(self) -> None:
        repo = UserRepository(self.configuration)
        users: list[User] = []
        for i in [1, 2, 3]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
            users.append(user)

        actual = repo.read_all()

        expected = {user.distinguished_name: user for user in users}
        self.assertEqual(actual, expected)

    def test_offset_skips_expected_users(self) -> None:
        repo = UserRepository(self.configuration)
        for i in [1, 2]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
        expected = {}
        for i in [3, 4, 5]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
            expected[user.distinguished_name] = user

        actual = repo.read_all(offset=2)

        self.assertEqual(actual, expected)

    def test_limit_returns_expected_users(self) -> None:
        repo = UserRepository(self.configuration)
        expected = {}
        for i in [1, 2, 3]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            expected[user.distinguished_name] = user
            repo.save(user)
        for i in [4, 5]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)

        actual = repo.read_all(limit=3)

        self.assertEqual(actual, expected)

    def test_offset_and_limit_combined(self) -> None:
        repo = UserRepository(self.configuration)
        for i in [1, 2, 3]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
        expected = {}
        for i in [4, 5]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
            expected[user.distinguished_name] = user
        for i in [6, 7]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)

        actual = repo.read_all(offset=3, limit=2)

        self.assertEqual(actual, expected)


class TestUserSearchFilter(UserRepositoryTestCase):
    """Unit tests for UserSearchFilter."""

    def test_includes_user_with_email(self) -> None:
        user = test_user()
        search_filter = UserSearchFilter(email="external@example.com")

        actual = search_filter.include(user)

        self.assertTrue(actual)

    def test_does_not_include_user_with_different_email(self) -> None:
        user = test_user()
        search_filter = UserSearchFilter(email="another@example.com")

        actual = search_filter.include(user)

        self.assertFalse(actual)


class TestSearch(UserRepositoryTestCase):
    """Unit tests for UserRepository.search."""

    def test_only_includes_users_matching_filter(self) -> None:
        repo = UserRepository(self.configuration)
        users: list[User] = []
        for i in [1, 2, 3]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
            users.append(user)

        actual = repo.search(UserSearchFilter(email="external_1@example.com"))

        expected = [users[0]]
        self.assertEqual(actual, expected)

    def test_only_uses_search_in_if_provided(self) -> None:
        repo = UserRepository(self.configuration)
        users: list[User] = []
        for i in [1, 2, 3]:
            user = test_user()
            user.email = "external_%d@example.com" % i
            repo.save(user)
            users.append(user)

        search_in_user = test_user()
        search_in_user.email = "user@search-in.com"
        search_in = [search_in_user]

        actual = repo.search(
            UserSearchFilter(email="user@search-in.com"), search_in=search_in
        )

        expected = [search_in_user]
        self.assertEqual(actual, expected)


class TestLockDB(UserRepositoryTestCase):
    """Unit tests for UserRepository._lock_user_db."""

    def test_cannot_acquire_exclusive_lock_after_exclusively_locked(self):
        repo = UserRepository(self.configuration)
        lock_path = "%s.lock" % repo._user_db_path

        with repo._lock_user_db(exclusive=True):
            with open(lock_path, "w+") as lock_handle:
                with self.assertRaises(IOError):
                    fcntl.flock(
                        lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB
                    )

    def test_cannot_acquire_exclusive_lock_after_nonexclusively_locked(self):
        repo = UserRepository(self.configuration)
        lock_path = "%s.lock" % repo._user_db_path

        with repo._lock_user_db(exclusive=False):
            with open(lock_path, "w+") as lock_handle:
                with self.assertRaises(IOError):
                    fcntl.flock(
                        lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB
                    )
