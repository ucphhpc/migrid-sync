#
# --- BEGIN_HEADER ---
#
# reject - Rejection of account requests.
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

"""Rejection of account requests."""

from __future__ import annotations

from urllib.parse import urlencode

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.lib.users.user import User
from mig.shared.base import canonical_user_with_peers, cert_field_map
from mig.shared.defaults import keyword_auto
from mig.shared.fileio import send_message_to_grid_notify
from mig.shared.notification import Notifier, send_email

REJECT_EMAIL_SUBJECT = (
    "{short_title} {auth_name} account request for {accreq_full_name} rejected"
)
REJECT_EMAIL_MESSAGE = """*** IMPORTANT: direct replies to this automated message will NOT be read! ***
This is an auto-generated account request rejection from {short_title}.

Reject message: {reason}

Please refer to the inline form help and the online account sign up intros for
detailed instructions.

To try again with most fields pre-filled please head to:
{anon_migoid_url}/cgi-sid/req{auth_type}.py?{accreq_query}

Feel free to contact the site support ({support_email}) if you are still in doubt.

Regards,
The {short_title} site operators.

> Rejected account request information:
> > ID: {accreq_id}
> > Created: {created}
> > Full name: {full_name}
> > E-mail: {email}
> > Organization: {organization}
> > Organizational unit: {organizational_unit}
> > Country: {country}
> > State: {state}
> > Locality: {locality}
> > Peer contact: {peers_full_name} <{peers_email}>
"""


def reject_account_request(
    configuration: object,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
    *,
    accreq_id: str,
    reason: str,
) -> str | None:
    """Reject the given account request.

    Args:
        configuration: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository.
        accreq_id: The account request ID of the account request to reject.
        reason: The reason for rejecting the account request.

    Returns:
        None if succesful, and a string with an error message if an error
        occurred.
    """
    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        return "account request not found"

    peer_contacts = user_repo.search(UserSearchFilter(accreq.peers_email))
    send_error = _send_reject_emails(
        configuration,
        accreq_id=accreq_id,
        accreq=accreq,
        peer_contacts=peer_contacts,
        reason=reason,
    )
    if send_error:
        return send_error

    try:
        accreq_repo.remove(accreq_id)
    except FileNotFoundError:
        return "account request not found"
    except Exception:
        return "error removing account request"

    return None


def _send_reject_emails(
    configuration: object,
    *,
    accreq_id: str,
    accreq: AccountRequest,
    peer_contacts: list[User],
    reason: str,
) -> str | None:
    """Sends reject e-mails to found peer contacts, the requesting peer, and the
    admin e-mail, and returning an error string if an error occurred.

    Returns:
        None if succesful, and a string with an error message if an error
        occurred.
    """
    email_subject, email_message = _format_reject_email(
        configuration, accreq_id, accreq, reason
    )

    for peer_contact in peer_contacts:
        if not send_email(
            configuration, peer_contact.email, email_subject, email_message
        ):
            return "failed to send e-mail to peer contact {}".format(
                peer_contact.email
            )

    if not send_email(
        configuration, accreq.email, email_subject, email_message
    ):
        return "failed to send e-mail to requesting peer {}".format(
            accreq.email
        )

    admin_email = configuration.admin_email  # type: ignore
    if not send_email(configuration, admin_email, email_subject, email_message):
        return "failed to send e-mail to admin {}".format(admin_email)

    return None


def _format_reject_email(
    configuration: object, accreq_id: str, accreq: AccountRequest, reason: str
) -> tuple[str, str]:
    """Formats and sends a rejection email.

    Returns:
        A tuple of the subject and message
    """
    email_subject = REJECT_EMAIL_SUBJECT.format(
        short_title=configuration.short_title,  # type: ignore
        auth_name=accreq.auth_name,
        accreq_full_name=accreq.full_name,
    )
    email_message = REJECT_EMAIL_MESSAGE.format(
        accreq_id=accreq_id,
        created=(
            accreq.created.strftime("%Y-%m-%d %H:%M:%S")
            if accreq.created
            else ""
        ),
        full_name=accreq.full_name,
        email=accreq.email,
        peers_full_name=accreq.peers_full_name,
        peers_email=accreq.peers_email,
        organization=accreq.organization,
        organizational_unit=accreq.organizational_unit,
        country=accreq.country,
        state=accreq.state,
        locality=accreq.locality,
        reason=reason,
        short_title=configuration.short_title,  # type: ignore
        auth_type=accreq.auth_type,
        accreq_query=_reject_email_account_request_query_string(
            configuration, accreq
        ),
        anon_migoid_url=configuration.migserver_https_sid_url,  # type: ignore
        support_email=configuration.support_email,  # type: ignore
    )

    return email_subject, email_message


def _reject_email_account_request_query_string(
    configuration: object, accreq: AccountRequest
) -> str:
    """Returns a query string for the account request page, that pre-fills the
    fields of the page with the values of the rejected account request, in
    order to make it easier to make another attempt at requesting access.
    """
    accreq_dict = accreq.to_dict()
    accreq_fields = [
        field for field in cert_field_map if accreq_dict.get(field)
    ]
    query_items = canonical_user_with_peers(
        configuration, accreq_dict, accreq_fields
    )
    # Mark ID fields as readonly in the form to limit errors
    query_items["ro_fields"] = keyword_auto
    return urlencode(query_items)
