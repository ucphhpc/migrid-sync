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

from mig.lib.accountreqs import AccountRequestRepository
from mig.lib.users.repository import UserRepository, UserSearchFilter
from mig.shared.notification import Notifier, send_email

REJECT_EMAIL_SUBJECT = "Account request was rejected by an administrator"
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
    else:
        # TODO: handle more peer contacts
        peer_contact = peer_contacts[0]

        email_subject = REJECT_EMAIL_SUBJECT.format()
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
        if not send_email(
            configuration,
            recipients=accreq.email,
            subject=email_subject,
            message=email_message,
        ):
            errors.append(
                "failed to send email to peer contact {}".format(
                    peer_contact.email
                )
            )

    try:
        accreq_repo.remove(accreq_id)
    except FileNotFoundError:
        errors.append("account request not found")
        return errors
    except Exception:
        errors.append("error removing account request")

    return errors
