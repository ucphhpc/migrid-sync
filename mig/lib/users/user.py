#
# --- BEGIN_HEADER ---
#
# user - Definition and logic of user records.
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

"""Definition and logic of user records."""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from mig.shared.base import mask_creds
from mig.shared.defaults import gdp_distinguished_field

log = logging.getLogger(__name__)


class UserAccountStatus(str, Enum):
    """An Enum representing valid account states."""

    ACTIVE = "active"
    TEMPORAL = "temporal"
    SUSPENDED = "suspended"
    RETIRED = "retired"
    LOCKED = "locked"


@dataclass
class User:
    """A user record."""

    country: str
    email: str
    created: datetime | None
    expire: datetime | None
    full_name: str
    locality: str
    openid_names: list[str]
    organization: str
    organizational_unit: str
    password: str
    password_hash: str
    state: str
    status: UserAccountStatus
    peer_dns: list[str]
    gdp: str | None = None
    unique_id: str | None = None
    main_id: str | None = None
    short_id: str | None = None
    roles: list[str] = field(default_factory=list)

    @property
    def distinguished_name(self) -> str:
        """Computes the distinguished_name based on the user fields.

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
            dn += "/{key}={val}".format(key=key, val=val or "NA")

        gdp = self.gdp
        if gdp:
            dn += "/{key}={val}".format(key=gdp_distinguished_field, val=gdp)

        return dn

    def to_dict(self) -> dict[str, Any]:
        """Returns a dictionary containing the data of the user
        record.
        """

        result = {
            "country": self.country,
            "created": self.created.timestamp() if self.created else None,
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
            "state": self.state,
            "peers": self.peer_dns,
            "unique_id": self.unique_id,
            "status": self.status.value,
            "role": " ".join(self.roles),
        }

        if self.unique_id:
            result["unique_id"] = self.unique_id

        if self.gdp:
            result[gdp_distinguished_field] = self.gdp

        if self.main_id:
            result["main_id"] = self.main_id

        if self.short_id:
            result["short_id"] = self.short_id

        return result

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> User | None:
        """Create a user record from the given data dictionary.

        Returns None if the data is not valid.
        """
        try:
            return cls(
                unique_id=data.get("unique_id"),
                main_id=data.get("main_id"),
                short_id=data.get("short_id"),
                country=data["country"],
                email=data["email"],
                created=(
                    datetime.fromtimestamp(data["created"])
                    if "created" in data and data["created"] is not None
                    else None
                ),
                expire=(
                    datetime.fromtimestamp(data["expire"])
                    if "expire" in data and data["expire"] is not None
                    else None
                ),
                full_name=data["full_name"],
                locality=data["locality"],
                openid_names=data.get("openid_names", []),
                organization=data["organization"],
                organizational_unit=data["organizational_unit"],
                password=data.get("password", ""),
                password_hash=data.get("password_hash", ""),
                state=data.get("state", ""),
                status=UserAccountStatus(data.get("status", "active")),
                peer_dns=data.get("peers", []),
                gdp=data.get(gdp_distinguished_field),
                roles=data.get("role", "").split(),
            )
        except Exception as err:
            log.warning(
                "Error initializing user record: error=%r data=%r",
                err,
                mask_creds(data),
            )
            return None

    def copy(self) -> User:
        return User(**asdict(self))
