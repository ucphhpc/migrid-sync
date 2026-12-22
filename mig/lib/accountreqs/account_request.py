#
# --- BEGIN_HEADER ---
#
# account_request - Definition and logic of account request records.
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

"""Definition and logic of account request records."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from mig.shared.base import mask_creds
from mig.shared.defaults import gdp_distinguished_field

log = logging.getLogger(__name__)


def _maybe_datetime_from_timestamp(value: float | None) -> datetime | None:
    """Returns a datetime from the given float value, or None otherwise."""
    if value is None:
        return None
    return datetime.fromtimestamp(value)


@dataclass
class AccountRequest:
    """An account request record."""

    comment: str
    country: str
    email: str
    expire: datetime | None
    full_name: str
    locality: str | None
    openid_names: list[str]
    organization: str
    organizational_unit: str | None
    password: str
    password_hash: str
    peers_full_name: str
    peers_email: str
    state: str
    auth: list[str] = field(default_factory=list)
    authorized: bool = False
    accepted_terms: datetime | None = None
    reset_token: str | None = None
    invalid: list[str] = field(default_factory=list)
    gdp: str | None = None
    cap_expire: bool = True

    @property
    def distinguished_name(self) -> str:
        """Computes the distinguished_name based on the account request fields.

        Please note that MiG certificates get empty fields set to NA, so this
        is translated here, too.
        """

        dn = ""
        for key, val in [
            ("C", self.country),
            ("ST", self.state),
            ("L", self.locality),
            ("O", self.organization),
            ("OU", self.organizational_unit),
            ("CN", self.full_name),
            ("emailAddress", self.email),
        ]:
            dn += "/%s=%s" % (key, val or "NA")

        gdp = self.gdp
        if gdp:
            dn += "/%s=%s" % (gdp_distinguished_field, gdp)

        return dn

    @property
    def auth_name(self) -> str:
        """A pretty auth name used in e-mails."""
        accreq_auth = self.auth[-1] if self.auth else "migoid"
        auth_type = accreq_auth.lstrip("mig").lstrip("ext")
        if auth_type == "oid":
            return "OpenID"
        elif auth_type == "cert":
            return "certificate"
        else:
            return "Unknown Auth"

    def to_masked_dict(self) -> dict[str, Any]:
        """Returns a dictionary containing the data of the account request, with
        sensitive fields (e.g. credentials) masked.
        """
        return mask_creds(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        """Returns a dictionary containing the data of the account request
        record.
        """

        result = {
            "cap_expire": self.cap_expire,
            "comment": self.comment,
            "country": self.country,
            "distinguished_name": self.distinguished_name,
            "email": self.email,
            "expire": self.expire.timestamp() if self.expire else None,
            "full_name": self.full_name,
            "locality": self.locality,
            "openid_names": self.openid_names,
            "organization": self.organization,
            "organizational_unit": self.organizational_unit,
            "password": self.password,
            "password_hash": self.password_hash,
            "peers_email": self.peers_email,
            "peers_full_name": self.peers_full_name,
            "state": self.state,
            "authorized": self.authorized,
            "auth": self.auth,
            "invalid": self.invalid,
        }

        if self.auth:
            result["auth"] = self.auth

        if self.reset_token:
            result["reset_token"] = self.reset_token

        if self.accepted_terms:
            result["accepted_terms"] = self.accepted_terms.timestamp()

        if self.gdp:
            result[gdp_distinguished_field] = self.gdp

        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AccountRequest | None:
        """Create an account request record from the given data dictionary.

        Returns None if the data is not valid.
        """
        try:
            return cls(
                comment=data["comment"],
                country=data["country"],
                email=data["email"],
                expire=_maybe_datetime_from_timestamp(data.get("expire")),
                full_name=data["full_name"],
                locality=data.get("locality"),
                openid_names=data["openid_names"],
                organization=data["organization"],
                organizational_unit=data.get("organizational_unit"),
                password=data["password"],
                password_hash=data["password_hash"],
                peers_email=data["peers_email"],
                peers_full_name=data["peers_full_name"],
                state=data["state"],
                gdp=data.get(gdp_distinguished_field),
                reset_token=data.get("reset_token"),
                accepted_terms=_maybe_datetime_from_timestamp(
                    data.get("accepted_terms")
                ),
                auth=data.get("auth", []),
                authorized=data.get("authorized", False),
                invalid=data.get("invalid", []),
            )
        except Exception as err:
            log.warning(
                "Error initializing account request: error=%r data=%r",
                err,
                mask_creds(data),
            )
            return None
