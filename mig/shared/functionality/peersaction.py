#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# --- BEGIN_HEADER ---
#
# peersaction - handle management of peers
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
# Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#
# --- END_HEADER ---
#

"""Peers management action back end"""

from __future__ import absolute_import

import base64
import datetime
import os
import re
import tempfile

from mig.lib.peers.legacy import manage_pending_peers, parse_peers
from mig.lib.peers.permissions import peers_permit_allowed
from mig.shared import returnvalues
from mig.shared.base import (
    client_id_dir,
    extract_field,
    fill_distinguished_name,
)
from mig.shared.defaults import (
    csrf_field,
    keyword_auto,
    peer_kinds,
    peers_expire_default_days,
    peers_expire_max_days,
    peers_expire_min_days,
    peers_fields,
    peers_filename,
)
from mig.shared.functional import REJECT_UNSET, validate_input
from mig.shared.handlers import get_csrf_limit, safe_handler
from mig.shared.htmlgen import html_post_helper
from mig.shared.init import (
    find_entry,
    initialize_main_variables,
    make_start_entry,
    make_title_entry,
)
from mig.shared.notification import send_email
from mig.shared.serial import dump, load
from mig.shared.url import urlencode
from mig.shared.useradm import get_full_user_map

peers_non_removal_actions = ["import", "add", "update", "accept"]
peer_actions = ["remove", "reject"] + peers_non_removal_actions


def signature():
    """Signature of the main function"""

    defaults = {
        "action": REJECT_UNSET,
        "peers_label": [""],
        "peers_kind": [""],
        "peers_expire": [""],
        "peers_format": REJECT_UNSET,
        "peers_content": REJECT_UNSET,
        "peers_invite": [""],
    }
    return ["text", defaults]


def main(client_id, user_arguments_dict, environ=None):
    """Main function wrapper used by front end"""

    if environ is None:
        environ = os.environ

    configuration, logger, output_objects, op_name = initialize_main_variables(
        client_id, op_header=False, op_menu=False
    )

    logger.debug("in peersaction: %s" % user_arguments_dict)

    return _main(
        configuration,
        logger,
        environ,
        op_name=op_name,
        output_objects=output_objects,
        client_id=client_id,
        user_arguments_dict=user_arguments_dict,
    )


def _main(
    configuration,
    logger,
    environ,
    op_name="",
    output_objects=None,
    client_id=None,
    user_arguments_dict=None,
    _safe_handler=safe_handler,
):
    """Actual main function to generate contents for the front end"""

    assert environ is not None, "required arg: environ"

    if logger is None:
        logger = configuration.logger

    # Create new output_objects list with start entry if None was supplied
    if output_objects is None:
        output_objects = [make_start_entry(), make_title_entry("")]

    defaults = signature()[1]
    validate_status, accepted = validate_input(
        user_arguments_dict, defaults, output_objects, allow_rejects=False
    )
    if not validate_status:
        return (accepted, returnvalues.CLIENT_ERROR)

    if not _safe_handler(
        configuration,
        "post",
        op_name,
        client_id,
        get_csrf_limit(configuration),
        accepted,
    ):
        output_objects.append(
            {
                "object_type": "error_text",
                "text": """Only accepting
CSRF-filtered POST requests to prevent unintended updates""",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    title_entry = find_entry(output_objects, "title")
    title_entry["text"] = "Save Peers"
    output_objects.append({"object_type": "header", "text": "Save Peers"})

    if not configuration.site_enable_peers:
        output_objects.append(
            {
                "object_type": "text",
                "text": """Peers use is disabled on this site.
Please contact the %s site support (%s) if you think it should be enabled.
"""
                % (configuration.short_title, configuration.support_email),
            }
        )
        return (output_objects, returnvalues.OK)

    user_map = get_full_user_map(configuration)
    user_dict = user_map.get(client_id, None)
    # Optional site-wide limitation of peers permission
    if not user_dict or not peers_permit_allowed(configuration, user_dict):
        logger.warning("user %s is not allowed to permit peers!" % client_id)
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Only privileged users can permit external peers!",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    # Validate that the kind is set if we are adding, importing, accepting, updating.
    # Allowing it to be unset for remove and reject actions.
    action = accepted["action"][-1].strip()
    kind = accepted["peers_kind"][-1].strip()

    if action in peers_non_removal_actions and kind == "":
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Kind must be set for add, import, accept and update actions",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    label = accepted["peers_label"][-1].strip()
    raw_expire = accepted["peers_expire"][-1].strip()
    peers_content = accepted["peers_content"]
    peers_format = accepted["peers_format"][-1].strip()
    peers_invite = accepted["peers_invite"][-1].strip()
    do_invite = peers_invite.lower() in ["on", "true", "yes", "1"]

    if action not in peer_actions:
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Unsupported peer action %r - only %s are allowed"
                % (action, ", ".join(peer_actions)),
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)
    if kind not in peer_kinds and kind != "":
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Unsupported peer kind %r - only %s are allowed"
                % (kind, ", ".join(peer_kinds)),
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)
    # TODO: implement and enable more formats?
    if peers_format not in ("csvform", "userid"):
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Only Import Peers is implemented so far!",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    updates = {
        "label": label,
        "kind": kind,
        "raw_expire": raw_expire,
    }

    return process_peer_action(
        configuration,
        output_objects,
        client_id,
        peers_content,
        action,
        peers_format,
        updates=updates,
        do_invite=do_invite,
        logger=logger,
    )


def process_peer_action(
    configuration,
    output_objects,
    client_id,
    peers_content,
    action,
    peers_format,
    updates=None,
    auto_expire=False,
    do_invite=False,
    logger=None,
):
    """
    Process a peer action request.
    """

    if logger is None:
        logger = configuration.logger

    support_email = configuration.support_email
    admin_email = configuration.admin_email
    short_title = configuration.short_title
    smtp_server = configuration.smtp_server
    user_pending = os.path.abspath(configuration.user_pending)

    if updates is None:
        updates = {}

    kind = updates.get("kind", "")
    label = updates.get("label", "")
    raw_expire = updates.get("raw_expire", "")

    expire = None
    now = datetime.datetime.now()
    try:
        if raw_expire:
            expire = datetime.datetime.strptime(raw_expire, "%Y-%m-%d")
            if now + datetime.timedelta(days=peers_expire_min_days) > expire:
                raise ValueError("specified expire is too short, must be more than %d days in the future!" % peers_expire_min_days)
            if now + datetime.timedelta(days=peers_expire_max_days) < expire:
                raise ValueError("specified expire is too far, must be less than %d days in the future!" % peers_expire_max_days)
        elif action in ["remove", "reject"]:
            # NOTE: we don't require an expire date for removes and rejects
            expire = now
        elif auto_expire:
            # No expire value was supplied, but we were granted the authority
            # to manufacture an expiry date based on the default. Raise an
            # exception thereby forcing the default logic to apply.
            raise ValueError("no expire date supplied")
    except Exception as exc:
        logger.warning(
            "expire %r could not be parsed into a valid date" % raw_expire
        )
        output_objects.append(
            {
                "object_type": "warning",
                "text": "End date must be %d - %d days from now - using default %d days"
                % (
                    peers_expire_min_days,
                    peers_expire_max_days,
                    peers_expire_default_days,
                ),
            }
        )
        expire = now
        expire += datetime.timedelta(days=peers_expire_default_days)

    # If reaching this point with no usable expire we cannot continue.
    try:
        expire = expire.date().isoformat()
    except AttributeError:
        output_objects.append(
            {
                "object_type": "error",
                "text": "An expire date is required but none was supplied",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    client_dir = client_id_dir(client_id)
    peers_path = os.path.join(
        configuration.user_settings, client_dir, peers_filename
    )
    try:
        all_peers = load(peers_path)
    except Exception as exc:
        logger.warning("could not load peers from: %s" % exc)
        all_peers = {}

    # Extract peer(s) from request
    peers, err = parse_peers(configuration, peers_content, peers_format)
    if not err and not peers:
        err = ["No valid peers provided"]
    if err:
        output_objects.append(
            {
                "object_type": "error_text",
                "text": "Parsing failed: %s" % ".\n ".join(err),
            }
        )
        output_objects.append(
            {
                "object_type": "link",
                "destination": "peers.py",
                "text": "Back to peers",
            }
        )
        return (output_objects, returnvalues.CLIENT_ERROR)

    client_name = extract_field(client_id, "full_name")
    client_email = extract_field(client_id, "email")

    # NOTE: general cases of operation here:
    # * import multiple peers in one go (add new, update existing)
    # * add one or more new peers
    # * update one or more existing peers
    # * remove one or more existing peers
    # * accept one or more pending requests
    # * reject one or more pending requests
    # The kind and expire values are generally applied for all included peers.

    # NOTE: we check all peers before any action
    for user in peers:
        fill_distinguished_name(user)
        peer_id = user["distinguished_name"]
        cur_peer = all_peers.get(peer_id, {})
        if "add" == action and cur_peer:
            output_objects.append(
                {
                    "object_type": "error_text",
                    "text": "Peer %r already exists!" % peer_id,
                }
            )
            return (output_objects, returnvalues.CLIENT_ERROR)
        elif "update" == action and not cur_peer:
            output_objects.append(
                {
                    "object_type": "error_text",
                    "text": "Peer %r does not exists!" % peer_id,
                }
            )
            return (output_objects, returnvalues.CLIENT_ERROR)
        elif "remove" == action and not cur_peer:
            output_objects.append(
                {
                    "object_type": "error_text",
                    "text": "Peer %r does not exists!" % peer_id,
                }
            )
            return (output_objects, returnvalues.CLIENT_ERROR)
        elif "accept" == action and cur_peer:
            output_objects.append(
                {
                    "object_type": "error_text",
                    "text": "Peer %r already accepted!" % peer_id,
                }
            )
            return (output_objects, returnvalues.CLIENT_ERROR)
        elif "reject" == action and cur_peer:
            output_objects.append(
                {
                    "object_type": "error_text",
                    "text": "Peer %r already accepted!" % peer_id,
                }
            )
            return (output_objects, returnvalues.CLIENT_ERROR)
        elif "import" == action and cur_peer:
            # Only warn on import with existing match
            output_objects.append(
                {
                    "object_type": "text",
                    "text": "Updating existing peer %r" % peer_id,
                }
            )

    # Now apply changes
    for user in peers:
        peer_id = user["distinguished_name"]
        cur_peer = all_peers.get(peer_id, {})

        # expire and kind is unconditionally reset on any peer operation
        # since they are both required for all peers
        user.update({"expire": expire, "kind": kind})

        add_label = action in peers_non_removal_actions
        if add_label:
            user.update({"label": label})

        if "add" == action:
            all_peers[peer_id] = user
        elif "update" == action:
            all_peers[peer_id] = user
        elif "remove" == action:
            del all_peers[peer_id]
        elif "accept" == action:
            all_peers[peer_id] = user
        elif "reject" == action:
            pass
        elif "import" == action:
            all_peers[peer_id] = user
        logger.info("%s peer %s" % (action, peer_id))

    try:
        dump(all_peers, peers_path)
        logger.debug(
            "%s %s peers %s in %s" % (client_id, action, all_peers, peers_path)
        )
        output_objects.append(
            {"object_type": "text", "text": "Completed %s peers" % action}
        )
        for user in peers:
            output_objects.append(
                {"object_type": "text", "text": "%(distinguished_name)s" % user}
            )
        if action in ["import", "add", "update"]:
            if do_invite:
                succeeded, failed = [], []
                email_header = "%s Invitation" % short_title
                email_msg_template = """Hi %%s,
This is an automatic email sent on behalf of %s who vouched for you to get a
user account on %s. You can accept the invitation by going to
%%s
entering a password of your choice and submitting the form.
If you do not want a user account you can safely ignore this email.

We would be grateful if you report any abuse of the invitation system to the
site administrators (%s).
""" % (client_name, short_title, admin_email)
                for peer_user in peers:
                    peer_name = peer_user["full_name"]
                    peer_email = peer_user["email"]
                    peer_url = os.path.join(
                        configuration.migserver_https_sid_url,
                        "cgi-sid",
                        "reqoid.py",
                    )
                    peer_req = {}
                    for field in peers_fields:
                        peer_req[field] = peer_user.get(field, "")
                    for (
                        explicit_field
                    ) in configuration.site_peers_explicit_fields:
                        field_name = "peers_%s" % explicit_field
                        if explicit_field == "full_name":
                            peer_req[field_name] = client_name
                        elif explicit_field == "email":
                            peer_req[field_name] = client_email
                        else:
                            logger.warning(
                                "unhandled explicit peers field: %s"
                                % explicit_field
                            )
                            continue
                    peer_req["comment"] = (
                        "Invited by %s (%s) for %s purposes"
                        % (client_name, client_email, kind)
                    )
                    # Mark ID fields as readonly in the form to limit errors
                    peer_req["ro_fields"] = keyword_auto
                    peer_url += "?%s" % urlencode(peer_req)
                    email_msg = email_msg_template % (peer_name, peer_url)
                    logger.info(
                        "Sending invitation: to: %s, header: %s, msg: %s, smtp_server: %s"
                        % (peer_email, email_header, email_msg, smtp_server)
                    )
                    if send_email(
                        configuration, peer_email, email_header, email_msg
                    ):
                        succeeded.append(peer_email)
                    else:
                        failed.append(peer_email)

                if failed:
                    output_objects.append(
                        {
                            "object_type": "error_text",
                            "text": """An error occurred trying to email the peer
invitation to %s . Please contact %s site support at %s or directly inform the
site admins (%s) if the problem persists.
"""
                            % (
                                ", ".join(failed),
                                short_title,
                                support_email,
                                admin_email,
                            ),
                        }
                    )
                if succeeded:
                    output_objects.append(
                        {
                            "object_type": "text",
                            "text": """Sent invitation to %s with a link to a mostly pre-filled %s account request
form with the exact ID fields you provided here."""
                            % (", ".join(succeeded), short_title),
                        }
                    )
            else:
                output_objects.append(
                    {
                        "object_type": "text",
                        "text": """Please tell your peers
to request an account at %s with the exact ID fields you provided here and
importantly mentioning the purpose and your email (%s) in the sign up Comment
field. Alternatively you can use the invite button to send out an email with a
link to a mostly prefilled request form."""
                        % (short_title, client_email),
                    }
                )
    except Exception as exc:
        logger.error(
            "Failed to save %s peers to %s: %s" % (client_id, peers_path, exc)
        )
        output_objects.append(
            {
                "object_type": "error_text",
                "text": """
Could not %s peers %r. Please contact %s site support at %s or manually inform
the admins (%s) if this error persists.
"""
                % (action, label, short_title, support_email, admin_email),
            }
        )
        return (output_objects, returnvalues.SYSTEM_ERROR)

    if action in ["accept", "reject"]:
        changed = [(i["distinguished_name"], i) for i in peers]
        if not manage_pending_peers(
            configuration, client_id, "remove", changed
        ):
            logger.warning(
                "could not update pending peers for %s after %s"
                % (client_id, action)
            )

    logger.info(
        "%s completed for peers for %s in %s" % (action, client_id, peers_path)
    )

    user_lines = []
    pretty_peers = {"label": label, "kind": kind, "expire": expire}
    for user in peers:
        user_lines.append(user["distinguished_name"])
    pretty_peers["user_lines"] = "\n".join(user_lines)
    email_header = "%s Peers %s from %s" % (short_title, action, client_name)
    email_msg = """Received %s peers from %s
""" % (action, client_id)
    email_msg += """
Kind: %(kind)s , Expire: %(expire)s, Label: %(label)s , Peers:
%(user_lines)s
""" % pretty_peers

    logger.info(
        "Sending email: to: %s, header: %s, msg: %s, smtp_server: %s"
        % (admin_email, email_header, email_msg, smtp_server)
    )
    if not send_email(configuration, admin_email, email_header, email_msg):
        output_objects.append(
            {
                "object_type": "error_text",
                "text": """
An error occurred trying to send the email about your %s peers to the site
administrators. Please contact %s site support at %s or manually inform the
admins (%s) if the problem persists.
"""
                % (action, short_title, support_email, admin_email),
            }
        )
        return (output_objects, returnvalues.SYSTEM_ERROR)

    output_objects.append(
        {
            "object_type": "text",
            "text": """
Informed the site admins about your %s peers action to let them accept peer
account requests you already validated."""
            % action,
        }
    )

    output_objects.append(
        {
            "object_type": "link",
            "destination": "peers.py",
            "text": "Back to peers",
        }
    )
    return (output_objects, returnvalues.OK)
