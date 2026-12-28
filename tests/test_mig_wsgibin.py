# -*- coding: utf-8 -*-
#
# --- BEGIN_HEADER ---
#
# test_mig_wsgibin - unit tests of the WSGI glue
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
# along with this program; if not, write to the Free Software
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301,
# USA.
#
# --- END_HEADER ---
#

"""Unit tests for the MiG WSGI glue"""

from __future__ import annotations

import codecs
import importlib
import os
import shutil
import stat
import sys
import unittest
from configparser import ConfigParser
from html.parser import HTMLParser
from typing import Any
from unittest.mock import Mock, patch

import mig.shared.returnvalues as returnvalues

# Imports required for the unit test wrapping
from mig.shared.base import (
    allow_script,
    brief_list,
    client_dir_id,
    client_id_dir,
    get_short_id,
    invisible_path,
)
from mig.shared.compat import SimpleNamespace

# Imports required for the unit tests themselves
from tests.support import (
    MIG_BASE,
    TEST_DATA_DIR,
    TEST_OUTPUT_DIR,
    MigTestCase,
    testmain,
)
from tests.support.snapshotsupp import SnapshotAssertMixin
from tests.support.wsgisupp import WsgiAssertMixin, prepare_wsgi


class DocumentBasicsHtmlParser(HTMLParser):
    """An HTML parser using builtin machinery to check basic html structure."""

    def __init__(self):
        HTMLParser.__init__(self)
        self._doctype = "none"
        self._saw_doctype = False
        self._saw_tags = False
        self._tag_html = "none"

    def handle_decl(self, decl):
        try:
            decltag, decltype = decl.split(" ")
        except Exception:
            decltag = ""
            decltype = ""

        if decltag.upper() == "DOCTYPE":
            self._saw_doctype = True
        else:
            decltype = "unknown"

        self._doctype = decltype

    def handle_starttag(self, tag, attrs):
        if tag == "html":
            if self._saw_tags:
                tag_html = "not_first"
            else:
                tag_html = "was_first"
            self._tag_html = tag_html
        self._saw_tags = True

    def assert_basics(self):
        if not self._saw_doctype:
            raise AssertionError("missing DOCTYPE")

        if self._doctype != "html":
            raise AssertionError("non-html DOCTYPE")

        if self._tag_html == "none":
            raise AssertionError("missing <html>")

        if self._tag_html != "was_first":
            raise AssertionError("first tag seen was not <html>")


class TitleExtractingHtmlParser(DocumentBasicsHtmlParser):
    """An HTML parser using builtin machinery which will extract the title."""

    def __init__(self):
        DocumentBasicsHtmlParser.__init__(self)
        self._title = None
        self._within_title = None

    def handle_data(self, *args, **kwargs):
        if self._within_title:
            self._title = args[0]

    def handle_starttag(self, tag, attrs):
        DocumentBasicsHtmlParser.handle_starttag(self, tag, attrs)

        if tag == "title":
            self._within_title = True

    def handle_endtag(self, tag):
        DocumentBasicsHtmlParser.handle_endtag(self, tag)

        if tag == "title":
            self._within_title = False

    def title(self, trim_newlines=False):
        self.assert_basics()

        if self._title and not self._within_title:
            if trim_newlines:
                return self._title.strip()
            else:
                return self._title
        elif self._within_title:
            raise AssertionError(None, "title end tag missing")
        else:
            raise AssertionError(None, "title was not encountered")


def _import_forcibly(module_name, relative_module_dir=None):
    """Custom import function to allow an import of a file for testing
    that resides within a non-module directory.
    """

    module_path = os.path.join(MIG_BASE, "mig")
    if relative_module_dir is not None:
        module_path = os.path.join(module_path, relative_module_dir)
    sys.path.append(module_path)
    mod = importlib.import_module(module_name)
    sys.path.pop(-1)  # do not leave the forced module path
    return mod


# Imports of the code under test (indirect import needed here)
migwsgi = _import_forcibly("migwsgi", relative_module_dir="wsgi-bin")


class FakeBackend:
    """Object with programmable behaviour that behave like a backend and
    captures details about the calls made to it. It allows the tests to
    assert against known outcomes as well as selectively trigger a wider
    range of codepaths.
    """

    def __init__(self):
        self.output_objects = [
            {"object_type": "start"},
            {"object_type": "title", "text": "ERROR"},
        ]
        self.return_value = returnvalues.ERROR

    def main(self, client_id, user_arguments_dict):
        return self.output_objects, self.return_value

    def set_response(self, output_objects, returnvalue):
        self.output_objects = output_objects
        self.return_value = returnvalue

    def to_import_module(self):
        def _import_module(module_path):
            return self

        return _import_module


class MigWsgibinTestCase(MigTestCase):
    """Common logic for test cases."""

    def _provide_configuration(self):
        return "testconfig"

    def get_application_kwargs(
        self, fake_backend: FakeBackend
    ) -> dict[str, Any]:
        return {
            "configuration": self.configuration,
            "_import_module": fake_backend.to_import_module(),
            "_set_os_environ": False,
        }

    # TODO: integrate all of this in the default prepare_wsgi?
    def _prepare_test(
        self,
        form_overrides: list[tuple[str, Any]] | None = None,
        custom_env: dict[str, str] | None = None,
    ) -> None:
        """Override common setup with form and environ values as needed"""

        # Set up a wsgi input with non-ascii bytes and open it in binary mode
        # If form_overrides is passed a list of tuples like [('key' 'val')] it
        # produces a fake_wsgi input on the form: b'key=val'
        self.fake_wsgi = prepare_wsgi(
            self.configuration, "http://localhost/", form=form_overrides
        )
        # override the default environ fields from wsgisupp
        if custom_env:
            self.fake_wsgi.environ.update(custom_env)

        self.application_args = (
            self.fake_wsgi.environ,
            self.fake_wsgi.start_response,
        )
        self.application_kwargs = self.get_application_kwargs(
            getattr(self, "fake_backend")
        )


class MigWsgibin(MigWsgibinTestCase, SnapshotAssertMixin, WsgiAssertMixin):
    """WSGI glue test cases"""

    def before_each(self):
        self.fake_backend = FakeBackend()
        self.fake_wsgi = prepare_wsgi(self.configuration, "http://localhost/")

        self.application_args = (
            self.fake_wsgi.environ,
            self.fake_wsgi.start_response,
        )
        self.application_kwargs = self.get_application_kwargs(self.fake_backend)

    def assertHtmlTitle(self, value, title_text=None, trim_newlines=False):
        assert title_text is not None

        parser = TitleExtractingHtmlParser()
        parser.feed(value)
        actual_title = parser.title(trim_newlines=trim_newlines)
        self.assertEqual(actual_title, title_text)

    def test_top_level_request_returns_status_ok(self):
        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)

    def test_objects_containing_only_title_has_expected_title(self):
        output_objects = [{"object_type": "title", "text": "TEST"}]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertHtmlTitle(output, title_text="TEST", trim_newlines=True)

    def test_objects_containing_only_title_matches_snapshot(self):
        output_objects = [{"object_type": "title", "text": "TEST"}]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertSnapshot(output, extension="html")

    def test_correct_content_length_with_utf8_in_output(self) -> None:
        ascii_text = "TEST"
        ascii_backend = FakeBackend()
        ascii_output_objects = [{"object_type": "title", "text": ascii_text}]
        ascii_backend.set_response(ascii_output_objects, returnvalues.OK)
        ascii_wsgi = prepare_wsgi(self.configuration, "http://localhost/")
        ascii_wsgi_result = migwsgi.application(
            ascii_wsgi.environ,
            ascii_wsgi.start_response,
            **self.get_application_kwargs(ascii_backend)
        )
        _, ascii_headers = self.assertWsgiResponse(
            ascii_wsgi_result, ascii_wsgi, 200
        )

        utf8_text = "ÆØÅÙ"  # 4 16 byte characters when UTF-8 encoded
        utf8_backend = FakeBackend()
        utf8_output_objects = [{"object_type": "title", "text": utf8_text}]
        utf8_backend.set_response(utf8_output_objects, returnvalues.OK)
        utf8_wsgi = prepare_wsgi(self.configuration, "http://localhost/")
        utf8_wsgi_result = migwsgi.application(
            utf8_wsgi.environ,
            utf8_wsgi.start_response,
            **self.get_application_kwargs(utf8_backend)
        )
        _, utf8_headers = self.assertWsgiResponse(
            utf8_wsgi_result, utf8_wsgi, 200
        )

        # Given that the characters in utf8_text each are 2 bytes when encoded
        # as UTF-8, the difference in Content-Length for each request should be
        # be 4 bytes (utf8_text having size 8, and ascii_text having size 4).
        #
        # We first assert that the texts for each request have the expected
        # difference in bytes size.
        expected_text_difference = 4
        actual_text_difference = len(utf8_text.encode()) - len(
            ascii_text.encode()
        )
        self.assertEqual(actual_text_difference, expected_text_difference)

        # And then we assert that the Content-Length for the utf-8 request has
        # the expected difference in size to the ascii request.
        actual_ascii_content_length = int(ascii_headers["Content-Length"])
        expected_utf8_content_length = (
            actual_ascii_content_length + expected_text_difference
        )
        actual_utf8_content_length = int(utf8_headers["Content-Length"])
        self.assertEqual(
            actual_utf8_content_length,
            expected_utf8_content_length,
        )


TEST_TEMPLATE_CACHE_DIR = os.path.join(TEST_OUTPUT_DIR, "__template_cache__")


class MigWsgibin_output_objects(
    MigWsgibinTestCase, WsgiAssertMixin, SnapshotAssertMixin
):
    """Unit tests for output_object related part of wsgi functions."""

    def after_each(self):
        shutil.rmtree(TEST_TEMPLATE_CACHE_DIR, ignore_errors=True)

    def before_each(self):
        self.fake_backend = FakeBackend()
        self.fake_wsgi = prepare_wsgi(self.configuration, "http://localhost/")

        self.application_args = (
            self.fake_wsgi.environ,
            self.fake_wsgi.start_response,
        )
        self.application_kwargs = self.get_application_kwargs(self.fake_backend)

    def _arrange_use_of_testplugin(self):
        templates_division = self.configuration.division("TEMPLATES")
        # overwrite the template source and cache directory to known locations for
        # the duration of the tests. this allows us to control which templates are
        # available as well as ensures the template cache directory is cleaned out
        # on test completion as part of the standard output directory cleanup
        templates_division.__dict__.update(
            {
                "base_packages": ["testplugin"],
                "cache_dir": TEST_TEMPLATE_CACHE_DIR,
            }
        )

        # provision template directories
        os.makedirs(TEST_TEMPLATE_CACHE_DIR)

        # allow the dummy plugin to be loaded
        sys.path.append(TEST_DATA_DIR)
        self._register_check(lambda: sys.path.pop())

        import testplugin  # type: ignore

        for package_name in testplugin.TEMPLATE_PACKAGES:
            os.makedirs(os.path.join(TEST_TEMPLATE_CACHE_DIR, package_name))

    def assertIsValidHtmlDocument(self, value):
        parser = DocumentBasicsHtmlParser()
        parser.feed(value)
        parser.assert_basics()

    def test_unknown_object_type_generates_valid_error_page(self):
        self.logger.forgive_errors()
        output_objects = [
            {
                "object_type": "nonexistent",  # trigger error handling path
            }
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertIsValidHtmlDocument(output)

    def test_objects_with_type_text(self):
        output_objects = [
            {"object_type": "title", "text": "TEST"},
            {
                "object_type": "text",
                "text": "some text",
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertSnapshotOfHtmlContent(output)

    def test_output_format_file_object_type_binary_returns(self) -> None:
        self._prepare_test(form_overrides=[("output_format", "file")])
        output_objects = [
            {
                "object_type": "binary",
                "data": b"\x01\x02\x03\x04",
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, headers = self.assertWsgiResponse(
            wsgi_result, self.fake_wsgi, 200
        )
        self.assertEqual(output, "\x01\x02\x03\x04")
        self.assertEqual(headers["Content-Length"], "4")

    @patch.object(migwsgi, "download_block_size", 10)
    def test_output_format_file_object_type_binary_multiple_chunks(
        self,
    ) -> None:
        binary_data = bytes(range(100))
        self._prepare_test(form_overrides=[("output_format", "file")])
        output_objects = [
            {
                "object_type": "binary",
                "data": binary_data,
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, headers = self.assertWsgiResponse(
            wsgi_result, self.fake_wsgi, 200
        )
        self.assertEqual(output, binary_data.decode())
        self.assertEqual(headers["Content-Length"], "100")

    def test_objects_with_type_template(self):
        output_objects = [
            {
                "object_type": "template",
                "template_name": "test_something",
                "template_group": "testplugin",
                "template_args": {"greeting": "here!!"},
            }
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)
        self._arrange_use_of_testplugin()

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertSnapshotOfHtmlContent(output, is_fragment=True)

    def test_objects_with_type_template_without_args(self):
        output_objects = [
            {
                "object_type": "template",
                "template_name": "test_empty",
                "template_group": "testplugin",
                "template_args": {},
            }
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)
        self._arrange_use_of_testplugin()

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)
        self.assertSnapshotOfHtmlContent(output, is_fragment=True)


class MigWsgibin_input_object(
    MigWsgibinTestCase, WsgiAssertMixin, SnapshotAssertMixin
):
    """Unit tests for input_object related part of wsgi functions."""

    DUMMY_BYTES = "dummyæøå-ßßß-value".encode("utf-8")

    def before_each(self):
        self.fake_backend = FakeBackend()
        self.fake_wsgi = None

    # NOTE: enabled with underlying wsgi use of Fieldstorage fixed
    def test_put_text_plain_with_binary_input_succeeds(self):
        test_form = [("_csrf", self.DUMMY_BYTES)]
        test_env = {
            "REQUEST_METHOD": "PUT",
            "CONTENT_TYPE": "text/plain",
            "CONTENT_LENGTH": "100",
        }
        self._prepare_test(test_form, test_env)

        output_objects = [
            # workaround invalid HTML being generated with no title object
            {"object_type": "title", "text": "TEST"},
            {
                "object_type": "text",
                "text": "some text",
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        # Must succeed with HTTP 200 when it parses input
        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)

    @unittest.skip("disabled with underlying wsgi use of Fieldstorage fixed")
    def test_put_text_plain_with_binary_input_fails(self):
        test_form = [("_csrf", self.DUMMY_BYTES)]
        test_env = {
            "REQUEST_METHOD": "PUT",
            "CONTENT_TYPE": "text/plain",
            "CONTENT_LENGTH": "100",
        }
        self._prepare_test(test_form, test_env)

        output_objects = [
            # workaround invalid HTML being generated with no title object
            {"object_type": "title", "text": "TEST"},
            {
                "object_type": "text",
                "text": "some text",
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        # TODO: can we add assertLogs to check error log explicitly?
        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        # Must fail with HTTP 500 from failing to parse input
        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 500)

    def test_post_url_encoded_with_binary_input_succeeds(self):
        test_form = [("_csrf", self.DUMMY_BYTES)]
        test_env = None
        self._prepare_test(test_form, test_env)

        output_objects = [
            # workaround invalid HTML being generated with no title object
            {"object_type": "title", "text": "TEST"},
            {
                "object_type": "text",
                "text": "some text",
            },
        ]
        self.fake_backend.set_response(output_objects, returnvalues.OK)

        wsgi_result = migwsgi.application(
            *self.application_args, **self.application_kwargs
        )

        # Must succeed with HTTP 200 when it parses input
        output, _ = self.assertWsgiResponse(wsgi_result, self.fake_wsgi, 200)


if __name__ == "__main__":
    testmain()
