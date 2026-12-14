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

from mig.lib.accountreqs import AccountRequest, AccountRequestRepository
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.lib.users.user import User
from mig.shared.fileio import send_message_to_grid_notify
from mig.shared.notification import Notifier, send_email

REJECT_EMAIL_SUBJECT = (
    "{short_title} {auth_name} account request for {accreq_full_name} rejected"
)
REJECT_EMAIL_MESSAGE = """Dear {full_name}

An account request created with this e-mail address was rejected.

Rejected account request information:
  ID: {accreq_id}
  Created: {created}
  Full name: {full_name}
  E-mail: {email}
  Organization: {organization}
  Organizational unit: {organizational_unit}
  Country: {country}
  State: {state}
  Locality: {locality}
  Peer contact: {peers_full_name} <{peers_email}>

The reason for the rejection was:
{reason}
"""


def reject_account_request(
    configuration: object,
    accreq_repo: AccountRequestRepository,
    user_repo: UserRepository,
    *,
    accreq_id: str,
    reason: str,
) -> list[str]:
    """Reject the given account request.

    Args:
        configuration: The MiG server configuration.
        accreq_repo: The account request repository.
        user_repo: The user repository.
        accreq_id: The account request ID of the account request to reject.
        reason: The reason for rejecting the account request.

    Returns:
        A list of errors that occurred during the rejection.
    """
    errors: list[str] = []

    accreq = accreq_repo.read(accreq_id)
    if accreq is None:
        errors.append("account request not found")
        return errors

    peer_contacts = user_repo.search(UserSearchFilter(accreq.peers_email))
    if not peer_contacts:
        errors.append("no valid peer contact found")

    _send_reject_emails(
        configuration,
        errors=errors,
        accreq_id=accreq_id,
        accreq=accreq,
        peer_contacts=peer_contacts,
        reason=reason,
    )

    try:
        accreq_repo.remove(accreq_id)
    except FileNotFoundError:
        errors.append("account request not found")
        return errors
    except Exception:
        errors.append("error removing account request")

    return errors


def _send_reject_emails(
    configuration: object,
    *,
    errors: list[str],
    accreq_id: str,
    accreq: AccountRequest,
    peer_contacts: list[User],
    reason: str,
) -> None:
    """Sends reject e-mails to found peer contacts, the requesting peer, and the
    admin e-mail. Adds errors to the given error list if e-mail sending fails
    for any of these.
    """
    email_subject, email_message = _format_reject_email(
        configuration, accreq_id, accreq, reason
    )

    for peer_contact in peer_contacts:
        if not send_email(
            configuration, peer_contact.email, email_subject, email_message
        ):
            errors.append(
                "failed to send e-mail to peer contact {}".format(
                    peer_contact.email
                )
            )

    if not send_email(
        configuration, accreq.email, email_subject, email_message
    ):
        errors.append(
            "failed to send e-mail to requesting peer {}".format(accreq.email)
        )

    admin_email = configuration.admin_email
    if not send_email(configuration, admin_email, email_subject, email_message):
        errors.append("failed to send e-mail to admin {}".format(admin_email))


def _format_reject_email(
    configuration: object, accreq_id: str, accreq: AccountRequest, reason: str
) -> tuple[str, str]:
    """Formats and sends a rejection email.

    Returns:
        A tuple of the subject and message
    """
    email_subject = REJECT_EMAIL_SUBJECT.format(
        short_title=configuration.short_title,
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
    )

    return email_subject, email_message
