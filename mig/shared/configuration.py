#!/usr/bin/python
#
# --- BEGIN_HEADER ---
#
# configuration - configuration wrapper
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
# -- END_HEADER ---
#

"""Configuration class"""

from __future__ import annotations

import base64
import copy
import datetime
import functools
import inspect
import logging
import os
import pwd
import re
import socket
import sys
import time
from builtins import object, range
from dataclasses import dataclass, field, fields
from enum import Enum
from types import SimpleNamespace
from typing import Any, Iterable

from future import standard_library

from mig.shared.defaults import (
    DEFAULT_GDP_ID_SCRAMBLE,
    DEFAULT_GDP_PATH_SCRAMBLE,
    GDP_SCRAMBLERS,
    keyword_auto_type,
)

# Init future py2/3 compatibility helpers

standard_library.install_aliases()


# NOTE: should be handled by future aliases but fails in PAM C extension
if sys.version_info[0] < 3:
    # NOTE: always use native py2 version here - new one causes unicode mess
    from ConfigParser import ConfigParser
else:
    from configparser import ConfigParser

# NOTE: protect migrid import from autopep8 reordering
try:
    from mig.shared.base import force_native_str
    from mig.shared.defaults import (
        CSRF_FULL,
        CSRF_MEDIUM,
        CSRF_MINIMAL,
        CSRF_WARN,
        DEFAULT_USER_ID_FORMAT,
        MIG_BASE,
        POLICY_CUSTOM,
        POLICY_HIGH,
        POLICY_MEDIUM,
        POLICY_MODERN,
        POLICY_NONE,
        POLICY_WEAK,
        cert_field_order,
        cert_valid_days,
        default_css_filename,
        default_twofactor_auth_apps,
        freeze_flavors,
        generic_valid_days,
        keyword_all,
        keyword_any,
        keyword_auto,
        keyword_env,
        keyword_file,
        mig_conf_section_dirname,
        oid_valid_days,
        valid_filter_methods,
        valid_user_id_formats,
    )
    from mig.shared.fileio import load_json, read_file, write_file
    from mig.shared.htmlgen import get_menu_items, vgrid_items
    from mig.shared.logger import SYSLOG_GDP, Logger
except ImportError as ioe:
    print("could not import migrid modules")


_CONFIGURATION_NOFORWARD_KEYS = set(
    [
        "self",
        "config_file",
        "mig_server_id",
        "disable_auth_log",
        "skip_log",
        "verbose",
        "logger",
        "log_path",
        "_divisions",
    ]
)


def include_section_contents(
    logger, config, section, load_path, verbose=False, reject_overrides=[]
):
    """Include additional section contents from load_path in config."""
    if not os.path.exists(load_path):
        msg = "no such %r section config in %s" % (section, load_path)
        if verbose:
            print(msg)
        logger.error(msg)
        return False

    logger.debug("include %r section from %s" % (section, load_path))
    section_config = ConfigParser()
    section_config.read([load_path])
    if section not in section_config.sections():
        msg = "missing required %r section in config %s" % (section, load_path)
        if verbose:
            print(msg)
        logger.error(msg)
        return False
    other_sections = [i for i in section_config.sections() if not i == section]
    if other_sections:
        msg = "only %r section will be read from %s" % (section, load_path)
        if verbose:
            print(msg)
        logger.warning(msg)
    if section not in config.sections():
        logger.debug("add %r section to main config" % section)
        config.add_section(section)
    for key, val in section_config.items(section):
        if key in reject_overrides:
            msg = "reject override core option %r in %r section" % (
                key,
                section,
            )
            if verbose:
                print(msg)
            logger.warning(msg)
            continue
        logger.debug("add config key %r in %r section" % (key, section))
        config.set(section, key, val)
    logger.debug("done including %r section to main config" % section)
    return True


def expand_external_sources(logger, val):
    """Expand a string containing ENV::NAME, FILE::PATH or FILE::PATH$$CACHE
    references to fill in the content of the corresponding environment, file or
    cache backed file. If cache is given a value will be attempted loaded from
    there if available with fall back to read value from file and write it in
    cache for use next time otherwise. Thus, cache can be used to speed up
    access to a value on a faster temporary location like tmpfs to avoid the
    disk overhead in each process.
    """
    if val.find("::") == -1:
        # logger.debug("nothing to expand in %r" % val)
        return val
    # logger.debug("expand any ENV and FILE content in %r" % val)
    env_pattern = "[a-zA-Z][a-zA-Z0-9_]+"
    cache_pattern = file_pattern = "[^ ]+"
    expanded = val
    expand_pairs = [(keyword_env, env_pattern), (keyword_file, file_pattern)]
    for key, pattern in expand_pairs:
        key_pattern = "%s::(%s)" % (key, pattern)
        # logger.debug("looking for key_pattern %r in %r" % (key_pattern,
        #                                                    expanded))
        for match in re.findall(key_pattern, expanded):
            # logger.debug("found match %r for key_pattern %r" % (match,
            #                                                     key_pattern))
            # logger.debug("looking up value in %s %r" % (key, match))
            if key == keyword_env:
                content = os.environ.get(match, "").strip()
            elif key == keyword_file:
                parts = match.split("$$")
                path, cache = parts[0], ""
                if parts[1:]:
                    cache = parts[1].strip()
                content = None
                if cache and os.path.exists(cache):
                    # logger.debug("loading conf content from cache in %r" %
                    #             cache)
                    content = read_file(cache, logger)
                if not content:
                    # logger.debug(
                    #    "reading conf content from file in %r" % cache)
                    content = read_file(path, logger)
                    if cache and content:
                        # logger.debug("caching conf content salt in %r" % cache)
                        write_file(content, cache, logger)
                if not content:
                    logger.warning("salt file not found or empty: %s" % path)
                    # NOTE: may be None at this point - force string
                    content = ""
                else:
                    content = content.strip()
            else:
                logger.error("unexpected key encountered: %r" % key)
            if not content:
                logger.warning(
                    "no %r content found for expansion of %r" % (key, match)
                )
            target = "%s::%s" % (key, match)
            logger.debug("expanded %r in conf to actual content" % val)
            expanded = expanded.replace(target, content)
    # NOTE: do NOT log expanded in production as it may disclose secrets
    # logger.debug("returning expanded %r value: %r" % (val, expanded))
    return expanded


class _SubstitutePlaceholders(Enum):
    ADMIN_EMAIL = object()
    FQDN = object()
    MIGSERVER_HTTPURL = object()
    MIGSERVER_ID = object()


def _generate_fix_missing_definitions():
    global_section = {
        "enable_server_dist": False,
        "auto_add_cert_user": False,
        "auto_add_oid_user": False,
        "auto_add_oidc_user": False,
        "auto_add_resource": False,
        "auto_add_user_permit": "distinguished_name:.*",
        "auto_add_user_with_peer": "distinguished_name:.*",
        "auto_add_filter_method": "",
        "auto_add_filter_fields": "",
        "server_fqdn": _SubstitutePlaceholders.FQDN,
        "support_email": "",
        "admin_email": _SubstitutePlaceholders.ADMIN_EMAIL,
        "admin_list": "",
        "ca_fqdn": "",
        "ca_smtp": "",
        "ca_user": "mig-ca",
        "jupyter_mount_files_dir": "~/state/jupyter_mount_files",
        "mrsl_files_dir": "~/state/mrsl_files/",
        "re_files_dir": "~/state/re_files/",
        "re_pending_dir": "~/state/re_pending/",
        "log_dir": "~/state/log/",
        "re_home": "~/state/re_home/",
        "grid_stdin": "~/mig/server/server.stdin",
        "im_notify_stdin": "~/mig/server/notify.stdin",
        "gridstat_files_dir": "~/state/gridstat_files/",
        "mig_server_home": "~/mig/server/",
        "mig_code_base": "~/mig/",
        "resource_home": "~/state/resource_home/",
        "resource_pending": "~/state/resource_pending/",
        "user_pending": "~/state/user_pending/",
        "vgrid_home": "~/state/vgrid_home/",
        "vgrid_files_home": "~/state/vgrid_files_home/",
        "vgrid_files_readonly": "~/state/vgrid_files_readonly/",
        "vgrid_files_writable": "~/state/vgrid_files_writable/",
        "vgrid_public_base": "~/state/vgrid_public_base/",
        "vgrid_private_base": "~/state/vgrid_private_base/",
        "user_home": "~/state/user_home/",
        "user_settings": "~/state/user_settings/",
        "user_db_home": "~/state/user_db_home/",
        "user_cache": "~/state/user_cache/",
        "user_messages": "~/state/user_messages/",
        "server_home": "~/state/server_home/",
        "webserver_home": "~/state/webserver_home/",
        "sessid_to_mrsl_link_home": "~/state/sessid_to_mrsl_link_home/",
        "sessid_to_jupyter_mount_link_home": "~/state/sessid_to_jupyter_mount_link_home/",
        "mig_system_files": "~/state/mig_system_files/",
        "mig_system_storage": "~/state/mig_system_storage",
        "mig_system_run": "~/state/mig_system_run/",
        "wwwpublic": "~/state/wwwpublic/",
        "server_cert": "~/certs/cert.pem",
        "server_key": "~/certs/key.pem",
        "ca_cert": "~/certs/ca.pem",
        "freeze_home": "~/state/freeze_home",
        "freeze_tape": "~/state/freeze_tape",
        "sharelink_home": "~/state/sharelink_home",
        "seafile_mount": "~/state/seafile_mount",
        "openid_store": "~/state/openid_store/",
        "sitestats_home": "~/state/sitestats_home/",
        "quota_home": "~/state/quota_home/",
        "accounting_home": "~/state/accounting_home/",
        "public_key_file": "",
        "events_home": "~/state/events_home/",
        "twofactor_home": "~/state/twofactor_home/",
        "gdp_home": "~/state/gdp_home/",
        "workflows_home": "~/state/workflows_home/",
        "workflows_db_home": "~/state/workflows_db_home/",
        "notify_home": "~/state/notify_home",
        "site_vgrid_links": "files web tracker workflows monitor",
        "site_vgrid_creators": "distinguished_name:.*",
        "site_vgrid_managers": "distinguished_name:.*",
        "site_vgrid_label": "VGrid",
        "site_cloud_access": "distinguished_name:.*",
        "site_signup_methods": "",
        "site_login_methods": "",
        "site_csrf_protection": "",
        "site_password_policy": "",
        "site_password_legacy_policy": "",
        "site_password_cracklib": "",
        "site_extra_scripts": [],
        "site_extra_styles": [],
        "hg_path": "/usr/bin/hg",
        "hgweb_scripts": "/usr/share/doc/mercurial-common/examples/",
        "trac_admin_path": "/usr/bin/trac-admin",
        "trac_ini_path": "~/mig/server/trac.ini",
        "trac_id_field": "email",
        "migserver_http_url": _SubstitutePlaceholders.MIGSERVER_HTTPURL,
        "migserver_https_url": "",
        "myfiles_py_location": "",
        "mig_server_id": _SubstitutePlaceholders.MIGSERVER_ID,
        "empty_job_name": "no_suitable_job-",
        "smtp_server": _SubstitutePlaceholders.FQDN,
        "smtp_sender": "",
        "smtp_send_as_user": False,
        "smtp_reply_to": "",
        "user_sftp_address": _SubstitutePlaceholders.FQDN,
        "user_sftp_port": 2222,
        "user_sftp_key": "~/certs/combined.pem",
        "user_sftp_key_pub": "~/certs/server.pub",
        "user_sftp_key_md5": "",
        "user_sftp_key_sha256": "",
        "user_sftp_key_from_dns": False,
        "user_sftp_auth": ["publickey", "password"],
        "user_sftp_alias": "",
        "user_sftp_log": "sftp.log",
        "user_sftp_subsys_address": _SubstitutePlaceholders.FQDN,
        "user_sftp_subsys_port": 22,
        "user_sftp_subsys_log": "sftp-subsys.log",
        "user_davs_address": _SubstitutePlaceholders.FQDN,
        "user_davs_port": 4443,
        "user_davs_key": "~/certs/combined.pem",
        "user_davs_key_sha256": "",
        "user_davs_auth": ["password"],
        "user_davs_alias": "",
        "user_davs_log": "davs.log",
        "user_ftps_address": _SubstitutePlaceholders.FQDN,
        "user_ftps_ctrl_port": 8021,
        "user_ftps_pasv_ports": list(range(8100, 8400)),
        "user_ftps_key": "~/certs/combined.pem",
        "user_ftps_key_sha256": "",
        "user_ftps_auth": ["password"],
        "user_ftps_alias": "",
        "user_ftps_log": "ftps.log",
        "user_seahub_url": "",
        "user_seafile_url": "",
        "user_seafile_auth": ["password"],
        "user_seafile_local_instance": False,
        "user_seafile_ro_access": False,
        "user_cloud_console_access": [],
        "user_cloud_ssh_auth": ["publickey"],
        "user_cloud_alias": "",
        "user_imnotify_address": "",
        "user_imnotify_port": 6667,
        "user_imnotify_channel": "",
        "user_imnotify_username": "",
        "user_imnotify_password": "",
        "user_imnotify_log": "imnotify.log",
        "user_chkuserroot_log": "chkchroot.log",
        "user_chksidroot_log": "chkchroot.log",
        "user_openid_address": _SubstitutePlaceholders.FQDN,
        "user_openid_port": 8443,
        "user_openid_key": "~/certs/combined.pem",
        "user_openid_auth": ["password"],
        "user_openid_alias": "",
        "user_openid_log": "openid.log",
        "user_openid_enforce_expire": True,
        "user_mig_oid_title": "",
        "user_ext_oid_title": "",
        "user_mig_oid_provider": "",
        "user_mig_oid_provider_alias": "",
        "user_ext_oid_provider": "",
        "user_openid_providers": [],
        "user_mig_oidc_title": "",
        "user_ext_oidc_title": "",
        "user_mig_oidc_provider": "",
        "user_ext_oidc_provider": "",
        "user_openidconnect_providers": [],
        "user_ext_oidc_issuer": "",
        "user_ext_oidc_audience": "",
        "user_mig_cert_title": "",
        "user_ext_cert_title": "",
        "user_monitor_log": "monitor.log",
        "user_sshmux_log": "sshmux.log",
        "user_events_log": "events.log",
        "user_cron_log": "cron.log",
        "user_janitor_log": "janitor.log",
        "user_transfers_log": "transfers.log",
        "user_notify_log": "notify.log",
        "user_auth_log": "auth.log",
        "user_shared_dhparams": "~/certs/dhparams.pem",
        "user_quota_log": "quota.log",
        "user_accounting_log": "accounting.log",
        "logfile": "server.log",
        "loglevel": "info",
        "sleep_period_for_empty_jobs": "80",
        "cputime_for_empty_jobs": "120",
        "min_seconds_between_live_update_requests": "120",
        "architectures": "X86 AMD64 IA64 SPARC SPARC64 ITANIUM SUN4U SPARC-T1",
        "scriptlanguages": "sh python java",
        "jobtypes": "batch bulk all",
        "lrmstypes": "Native Native-execution-leader Batch Batch-execution-leader",
    }
    scheduler_section = {
        "algorithm": "FairFit",
        "expire_after": "99999999999",
        "job_retries": "4",
    }
    monitor_section = {
        "sleep_secs": "60",
        "sleep_update_totals": "600",
        "slackperiod": "600",
    }
    settings_section = {
        "language": "English",
        "user_interface": ["V3", "V2", "V4"],
        "submitui": ["fields", "textarea", "files"],
    }
    feasibility_section = {
        "resource_seen_within_hours": "24",
        "skip_validation": "",
        "job_cond_green": "ARCHITECTURE PLATFORM \
                          RUNTIMEENVIRONMENT VERIFYFILES VGRID",
        "job_cond_yellow": "DISK MEMORY CPUTIME",
        "job_cond_orange": "CPUCOUNT NODECOUNT",
        "job_cond_red": "EXECUTABLES INPUTFILES REGISTERED \
                          SEEN_WITHIN_X",
        "enable_suggest": "False",
        "suggest_threshold": "GREEN",
    }
    workflows_section = {
        "vgrid_tasks_home": ".workflow_tasks_home/",
        "vgrid_patterns_home": ".workflow_patterns_home/",
        "vgrid_recipes_home": ".workflow_recipes_home/",
        "vgrid_history_home": ".workflow_history_home/",
    }
    quota_section = {
        "backend": "lustre",
        "update_interval": 3600,
        "user_limit": 1024**4,
        "vgrid_limit": 1024**4,
    }
    accounting_section = {"update_interval": 3600}
    templates_section = {
        "base_packages": keyword_auto,
        "cache_dir": keyword_auto,
    }

    return {
        "GLOBAL": global_section,
        "SCHEDULER": scheduler_section,
        "MONITOR": monitor_section,
        "SETTINGS": settings_section,
        "FEASIBILITY": feasibility_section,
        "WORKFLOWS": workflows_section,
        "QUOTA": quota_section,
        "ACCOUNTING": accounting_section,
        "TEMPLATES": templates_section,
    }


def _split_non_empty_list(value):
    maybe_list = value.split(" ")
    if len(maybe_list) == 1 and maybe_list[0] == "":
        return []
    return maybe_list


_FIX_MISSING_DEFINITIONS = _generate_fix_missing_definitions()


def fix_missing(config_file, verbose=False, fqdn=None, user=None, print=print):
    """Add missing configuration options  used by checkconf script"""

    if fqdn is None:
        fqdn = socket.getfqdn()
    if user is None:
        user = os.getenv("USER", "mig")

    _marker_substitutions = {
        _SubstitutePlaceholders.ADMIN_EMAIL: "%s@%s" % (user, fqdn),
        _SubstitutePlaceholders.FQDN: fqdn,
        _SubstitutePlaceholders.MIGSERVER_HTTPURL: "http://%s" % (fqdn,),
        _SubstitutePlaceholders.MIGSERVER_ID: "%s.0" % (fqdn,),
    }
    assert set(_marker_substitutions.keys()) == set(_SubstitutePlaceholders)

    config = ConfigParser()
    config.read([config_file])

    modified = False
    for section, settings in _FIX_MISSING_DEFINITIONS.items():
        if section not in config.sections():
            config.add_section(section)

        for option, value in settings.items():
            if not config.has_option(section, option):
                if isinstance(value, _SubstitutePlaceholders):
                    value = _marker_substitutions[value]

                # only string values can be set - coerce the value as is
                # required so set the same thing as output when verbose
                value_to_set = str(value)

                if verbose:
                    print(
                        "setting %s->%s to %s" % (section, option, value_to_set)
                    )
                config.set(section, option, value_to_set)
                modified = True
    if modified:
        backup_path = "%s.%d" % (config_file, time.time())
        print(
            "Backing up existing configuration to %s as update removes all comments"
            % backup_path
        )
        fd = open(config_file, "r")
        backup_fd = open(backup_path, "w")
        backup_fd.writelines(fd.readlines())
        backup_fd.close()
        fd.close()
        fd = open(config_file, "w")
        config.write(fd)
        fd.close()


def _configuraton_dict_without_noforward_keys(configuration_like):
    return {
        k: v
        for k, v in configuration_like.__dict__.items()
        if k not in _CONFIGURATION_NOFORWARD_KEYS
    }


class NativeConfigParser(ConfigParser):
    """Wraps configparser.ConfigParser to force get method to return native
    string instead of always returning unicode.
    """

    def get(self, *args, **kwargs):
        """Wrap in force native string"""
        return force_native_str(ConfigParser.get(self, *args, **kwargs))


@dataclass
class Configuration:
    """Server configuration in parsed form."""

    # Optional conf options with default values
    state_path: str = field(
        default_factory=lambda: os.path.expanduser("~/state")
    )
    mig_path: str = field(default_factory=lambda: os.path.expanduser("~/mig"))
    certs_path: str = field(
        default_factory=lambda: os.path.expanduser("~/certs")
    )

    # Mandatory conf options
    mig_server_id: str = ""
    mrsl_files_dir: str = ""
    re_files_dir: str = ""
    re_pending_dir: str = ""
    log_dir: str = ""
    re_home: str = ""
    grid_stdin: str = ""
    im_notify_stdin: str = ""
    gridstat_files_dir: str = ""
    mig_server_home: str = ""
    mig_code_base: str = ""
    server_fqdn: str = ""
    support_email: str = ""
    admin_email: str = ""
    admin_list: list[str] = field(default_factory=list)
    ca_fqdn: str = ""
    ca_smtp: str = ""
    ca_user: str = "mig-ca"
    resource_home: str = ""
    site_title: str = ""
    short_title: str = "MiG"
    vgrid_home: str = ""
    vgrid_public_base: str = ""
    vgrid_private_base: str = ""
    vgrid_files_home: str = ""
    vgrid_files_readonly: str = ""
    vgrid_files_writable: str = ""
    vgrid_owners: str = "owners"
    vgrid_members: str = "members"
    vgrid_resources: str = "resources"
    vgrid_triggers: str = "triggers"
    vgrid_settings: str = "settings"
    vgrid_workflow_job_queue: str = "workflowjobqueue"
    vgrid_sharelinks: str = "sharelinks"
    vgrid_monitor: str = "monitor"
    resource_pending: str = ""
    user_pending: str = ""
    webserver_home: str = ""
    user_home: str = ""
    user_settings: str = ""
    user_db_home: str = ""
    user_cache: str = ""
    user_messages: str = ""
    freeze_home: str = ""
    freeze_tape: str = ""
    sharelink_home: str = ""
    events_home: str = ""
    twofactor_home: str = ""
    gdp_home: str = ""
    workflows_home: str = ""
    workflows_db_home: str = ""
    notify_home: str = ""
    seafile_mount: str = ""
    openid_store: str = ""
    sitestats_home: str = ""
    quota_home: str = ""
    accounting_home: str = ""
    workflows_vgrid_tasks_home: str = ""
    workflows_vgrid_patterns_home: str = ""
    workflows_vgrid_recipes_home: str = ""
    workflows_vgrid_history_home: str = ""
    site_user_id_format: str = DEFAULT_USER_ID_FORMAT
    site_autolaunch_page: str = ""
    site_landing_page: str = ""
    site_skin: str = ""
    site_collaboration_links: list[str] = field(
        default_factory=lambda: ["default"]
    )
    site_vgrid_links: list[str] = field(default_factory=list)
    site_default_vgrid_links: list[str] = field(default_factory=list)
    site_advanced_vgrid_links: list[str] = field(default_factory=list)
    site_vgrid_creators: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    site_vgrid_managers: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    site_vgrid_label: str = "VGrid"
    site_cloud_access: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    # Allowed signup and login methods in prioritized order,
    site_signup_methods: list[str] = field(default_factory=lambda: ["extcert"])
    site_login_methods: list[str] = field(default_factory=lambda: ["extcert"])
    site_signup_hint: str = ""
    site_signup_prefilter: list[tuple[str, str]] = field(
        default_factory=lambda: [("email", ".*")]
    )
    site_peers_prefilter: list[tuple[str, str]] = field(
        default_factory=lambda: [("peers_email", ".*")]
    )
    site_peers_permit: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    site_peers_notice: str = ""
    # TODO: switch to CSRF_FULL when rpc and scripts are ready?
    # Default to medium CSRF protection for now to protect all web access
    site_csrf_protection: str = CSRF_MEDIUM
    # Default to POLICY_MEDIUM to avoid reduce risk of dictionary attacks etc.
    site_password_policy: str = POLICY_MEDIUM
    site_password_legacy_policy: bool = False
    site_password_cracklib: bool = False

    # Salt values which are undonditionally populated on configuration load
    site_crypto_salt: bytes = b""
    site_password_salt: str = ""
    site_digest_salt: bytes = b""

    site_extra_userpage_scripts: str = ""
    site_extra_userpage_styles: str = ""
    hg_path: str = ""
    hgweb_scripts: str = ""
    trac_admin_path: str = ""
    trac_ini_path: str = ""
    trac_id_field: str = ""
    smtp_server: str = ""
    smtp_sender: str = ""
    smtp_send_as_user: bool = False
    smtp_reply_to: str = ""
    user_sftp_address: str = ""
    user_sftp_port: int = 2222
    user_sftp_show_address: str = ""
    user_sftp_show_port: int = 2222
    user_sftp_key: str = ""
    user_sftp_key_pub: str = ""
    user_sftp_key_md5: str = ""
    user_sftp_key_sha256: str = ""
    user_sftp_key_from_dns: bool = False
    user_sftp_auth: list[str] = field(
        default_factory=lambda: ["publickey", "password"]
    )
    user_sftp_alias: str = ""
    user_sftp_log: str = "sftp.log"
    user_sftp_window_size: int = 0
    user_sftp_max_packet_size: int = 0
    user_sftp_max_sessions: int = -1
    user_sftp_subsys_address: str = ""
    user_sftp_subsys_port: int = 22
    user_sftp_subsys_log: str = "sftp-subsys.log"
    user_davs_address: str = ""
    user_davs_port: int = 4443
    user_davs_show_address: str = ""
    user_davs_show_port: int = 4443
    user_davs_key: str = ""
    user_davs_key_sha256: str = ""
    user_davs_auth: list[str] = field(default_factory=lambda: ["password"])
    user_davs_alias: str = ""
    user_davs_log: str = "davs.log"
    user_ftps_address: str = ""
    user_ftps_ctrl_port: int = 8021
    user_ftps_pasv_ports: list[int] = field(
        default_factory=lambda: list(range(8100, 8400))
    )
    user_ftps_show_address: str = ""
    user_ftps_show_ctrl_port: int = 8021
    user_ftps_key: str = ""
    user_ftps_key_sha256: str = ""
    user_ftps_auth: list[str] = field(default_factory=lambda: ["password"])
    user_ftps_alias: str = ""
    user_ftps_log: str = "ftps.log"
    # Default to /seafile on same https base address
    user_seahub_url: str = "/seafile"
    user_seareg_url: str = ""
    user_seafile_url: str = ""
    user_seafile_auth: list[str] = field(default_factory=lambda: ["password"])
    user_seafile_alias: str = ""
    user_seafile_local_instance: bool = False
    user_seafile_ro_access: bool = False
    user_duplicati_protocols: list[str] | keyword_auto_type = keyword_auto
    user_cloud_console_access: list[str] = field(default_factory=list)
    user_cloud_ssh_auth: list[str] = field(
        default_factory=lambda: ["publickey"]
    )
    user_cloud_alias: str = ""
    user_openid_address: str = ""
    user_openid_port: int = 8443
    user_openid_show_address: str = ""
    user_openid_show_port: int = 8443
    user_openid_key: str = ""
    user_openid_auth: list[str] = field(default_factory=lambda: ["password"])
    user_openid_alias: str = ""
    user_openid_log: str = "openid.log"
    user_openid_enforce_expire: bool = True
    user_mig_oid_title: str = ""
    user_ext_oid_title: str = ""
    user_mig_oid_provider: str = ""
    user_mig_oid_provider_alias: str = ""
    user_ext_oid_provider: str = ""
    user_openid_providers: list[str] = field(default_factory=list)
    user_mig_oidc_title: str = ""
    user_ext_oidc_title: str = ""
    user_mig_oidc_provider: str = ""
    user_ext_oidc_provider: str = ""
    user_openidconnect_providers: list[str] = field(default_factory=list)
    user_ext_oidc_issuer: str = ""
    user_ext_oidc_audience: str = ""
    user_mig_cert_title: str = ""
    user_ext_cert_title: str = ""
    user_monitor_log: str = "monitor.log"
    user_sshmux_log: str = "sshmux.log"
    user_events_log: str = "events.log"
    user_cron_log: str = "cron.log"
    user_janitor_log: str = "janitor.log"
    user_transfers_log: str = "transfers.log"
    user_notify_log: str = "notify.log"
    user_auth_log: str | None = "auth.log"
    user_shared_dhparams: str = ""
    user_quota_log: str = "quota.log"
    user_accounting_log: str = "accounting.log"
    user_imnotify_address: str = ""
    user_imnotify_port: int = 6667
    user_imnotify_channel: str = ""
    user_imnotify_username: str = ""
    user_imnotify_password: str = ""
    user_imnotify_log: str = "imnotify.log"
    user_chkuserroot_log: str = "chkchroot.log"
    user_chksidroot_log: str = "chkchroot.log"
    server_home: str = ""
    jupyter_mount_files_dir: str = ""
    sessid_to_mrsl_link_home: str = ""
    sessid_to_jupyter_mount_link_home: str = ""
    mig_system_files: str = ""
    mig_system_storage: str = ""
    mig_system_run: str = ""
    empty_job_name: str = ""
    migserver_http_url: str = ""
    migserver_https_url: str = ""
    migserver_public_url: str = ""
    migserver_public_alias_url: str = ""
    migserver_https_mig_cert_url: str = ""
    migserver_https_ext_cert_url: str = ""
    migserver_https_mig_oid_url: str = ""
    migserver_https_ext_oid_url: str = ""
    migserver_https_mig_oidc_url: str = ""
    migserver_https_ext_oidc_url: str = ""
    migserver_https_sid_url: str = ""
    sleep_period_for_empty_jobs: str = ""
    min_seconds_between_live_update_requests: int = 0
    cputime_for_empty_jobs: int = 0
    myfiles_py_location: str = ""
    public_key_file: str = ""
    wwwpublic: str = ""
    wwwserve_max_bytes: int = -1
    enable_server_dist: bool = False
    sleep_secs: int = 0
    sleep_update_totals: int = 0
    slackperiod: int = 0
    architectures: list[str] = field(default_factory=list)
    scriptlanguages: list[str] = field(default_factory=list)
    jobtypes: list[str] = field(default_factory=list)
    lrmstypes: list[str] = field(default_factory=list)
    storage_protocols: list[str] | keyword_auto_type = keyword_auto
    server_cert: str = ""
    server_key: str = ""
    passphrase_file: str = ""
    ca_file: str = ""
    ca_dir: str = ""
    sched_alg: str = "FirstFit"
    expire_after: int = 86400
    job_retries: int = 4
    logfile: str = ""
    loglevel: str = ""

    gdp_ref_map: dict[str, Any] = field(default_factory=dict)
    peers: dict[str, Any] | None = None

    # feasibility
    resource_seen_within_hours: int = 24
    skip_validation: list[str] = field(default_factory=list)
    job_cond_green: list[str] = field(
        default_factory=lambda: [
            "ARCHITECTURE",
            "PLATFORM",
            "RUNTIMEENVIRONMENT",
            "VERIFYFILES",
            "VGRID",
        ]
    )
    job_cond_yellow: list[str] = field(
        default_factory=lambda: ["DISK", "MEMORY", "CPUTIME"]
    )
    job_cond_orange: list[str] = field(
        default_factory=lambda: ["CPUCOUNT", "NODECOUNT"]
    )
    job_cond_red: list[str] = field(
        default_factory=lambda: [
            "EXECUTABLES",
            "INPUTFILES",
            "REGISTERED",
            "SEEN_WITHIN_X",
        ]
    )
    enable_suggest: bool = False
    suggest_threshold: str = "GREEN"

    # Max number of jobs to migrate in each migration batch
    migrate_limit: int = 3

    # seconds before peer data expires
    expire_peer: int = 600
    language: list[str] = field(default_factory=lambda: ["English"])
    user_interface: list[str] = field(
        default_factory=lambda: ["V3", "V2", "V4"]
    )
    new_user_default_ui: str = keyword_auto
    submitui: list[str] = field(
        default_factory=lambda: ["fields", "textarea", "files"]
    )

    # Init user default page with no selection to use site landing page
    default_page: list[str] = field(default_factory=lambda: [""])

    # directory for usage records, initially None (means: do not generate)
    usage_record_dir: dict[str, Any] | None = None

    auto_add_cert_user: bool = False
    auto_add_oid_user: bool = False
    auto_add_oidc_user: bool = False
    auto_add_resource: bool = False
    auto_add_user_permit: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    auto_add_user_with_peer: list[tuple[str, str]] = field(
        default_factory=lambda: [("distinguished_name", ".*")]
    )
    auto_add_filter_method: str = ""
    auto_add_filter_fields: list[str] = field(default_factory=list)

    cloud_services: list[dict[str, Any]] = field(default_factory=list)

    # other configuration options
    include_sections: str = ""

    site_enable_migadmin: bool = False
    site_migadmin_view_access: list[str] = field(
        default_factory=lambda: [keyword_any]
    )
    site_migadmin_act_access: list[str] = field(
        default_factory=lambda: [keyword_any]
    )
    site_enable_peers: bool = False
    site_peers_mandatory: bool = False
    site_peers_explicit_fields: list[str] = field(default_factory=list)
    site_peers_contact_hint: str = (
        "employed and authorized to invite you as peer"
    )
    site_enable_jobs: bool = True
    site_enable_resources: bool = True
    site_enable_workflows: bool = False
    site_enable_workflow_history: bool = False
    site_enable_events: bool = True
    site_enable_sftp: bool = False
    site_enable_sftp_subsys: bool = False

    site_enable_davs: bool = False
    site_enable_davs_legacy_tls: bool = False
    site_enable_ftps_legacy_tls: bool = False
    site_enable_ftps: bool = False
    site_enable_seafile: bool = False
    site_enable_put: bool = False

    site_enable_duplicati: bool = False
    site_enable_cloud: bool = False
    site_enable_gravatars: bool = True
    site_io_account_expire: bool = False
    site_enable_twofactor: bool = False
    site_twofactor_mandatory_protos: list[str] = field(default_factory=list)
    site_twofactor_strict_address: bool = False
    site_twofactor_auth_apps: Iterable[str] = field(default_factory=list)
    site_enable_crontab: bool = False
    site_enable_janitor: bool = False
    site_enable_notify: bool = False
    site_enable_imnotify: bool = False
    site_enable_user_messages: bool = False
    site_enable_openid: bool = False
    site_enable_openid_legacy_tls: bool = False
    site_enable_sshmux: bool = True

    notify_protocols: list[str] = field(default_factory=list)
    site_enable_jupyter: bool = False

    jupyter_services: list[dict[str, Any]] = field(default_factory=list)
    res_default_mount_re = "SSHFS-2.X-1"
    quota_backend: str | None = None
    quota_update_interval: int | None = None
    quota_user_limit: int | None = None
    quota_vgrid_limit: int | None = None
    accounting_update_interval: int | None = None
    site_images = "/images"
    site_assets = "/assets"
    site_autolaunch_page = "/cgi-bin/autolaunch.py"
    site_landing_page = "/cgi-bin/home.py"
    site_skin = "migrid-basic"
    site_skin_base: str = ""
    site_user_redirect = "/cert_redirect"
    site_base_menu: list[str] = field(default_factory=lambda: ["default"])
    site_default_menu: list[str] = field(
        default_factory=lambda: [
            "home",
            "files",
            "submitjob",
            "jobs",
            "resources",
            "vgrids",
            "downloads",
            "runtimeenvs",
            "people",
            "settings",
            "setup",
            "crontab",
            "account",
            "docs",
            "logout",
        ]
    )
    site_simple_menu: list[str] = field(
        default_factory=lambda: [
            "home",
            "files",
            "vgrids",
            "settings",
            "logout",
        ]
    )
    site_advanced_menu: list[str] = field(
        default_factory=lambda: [
            "home",
            "submitjob",
            "files",
            "jobs",
            "vgrids",
            "resources",
            "downloads",
            "runtimeenvs",
            "people",
            "settings",
            "setup",
            "crontab",
            "docs",
            "logout",
        ]
    )
    site_user_menu: list[str] = field(default_factory=list)
    site_vgrid_links: list[str] = field(
        default_factory=lambda: [
            "files",
            "web",
            "tracker",
            "workflows",
            "monitor",
        ]
    )

    site_extra_userpage_scripts: list[str] = field(default_factory=list)
    site_extra_userpage_styles: list[str] = field(default_factory=list)
    site_script_deps: list[str] = field(default_factory=list)
    site_external_doc: str = "https://github.com/ucphhpc/migrid-sync/wiki"
    site_enable_wsgi: bool = False
    site_enable_widgets: bool = False
    site_enable_styling: bool = False
    site_user_css: str = ""
    site_enable_griddk: bool = False
    site_enable_freeze: bool = False
    site_permanent_freeze: list[str] = field(
        default_factory=lambda: list(freeze_flavors)
    )
    site_freeze_admins: list[str] = field(default_factory=list)
    site_freeze_to_tape: str = ""
    site_freeze_doi_url: str = ""
    site_freeze_doi_url_field: str = "landingpage"
    site_freeze_doi_text: str = ""
    site_enable_sharelinks: bool = False
    site_sharelink_length: int = 10
    site_enable_quota: bool = False
    site_enable_accounting: bool = False
    site_enable_transfers: bool = False
    site_enable_gdp: bool = False

    gdp_id_scramble: str = DEFAULT_GDP_ID_SCRAMBLE
    # Fall back to default
    gdp_path_scramble: str = DEFAULT_GDP_PATH_SCRAMBLE
    gdp_email_notify: bool = True
    gdp_data_categories: list[str] = field(default_factory=list)
    site_enable_put: bool = False
    site_transfers_from: list[str] = field(default_factory=list)
    site_transfer_log: str = "transfer.log"
    site_support_snippet_url: str = "/public/support-snippet.html"
    site_about_snippet_url: str = "/public/about-snippet.html"
    site_tips_snippet_url: str = "/public/tips-snippet.html"
    site_status_url: str = "/public/status.html"
    site_enable_sitestatus: bool = True
    site_status_events: str = "/public/status-events.json"
    site_status_system_match: list[str] = field(
        default_factory=lambda: [keyword_any]
    )
    site_security_scanners: list[str] = field(default_factory=list)
    site_gpg_passphrase: str | None = None
    site_swrepo_url: str = ""
    site_default_css: str = ""
    site_static_css: str = ""
    site_custom_css: str = ""
    site_fav_icon: str = ""
    site_logo_left: str = ""
    site_logo_center = "Minimum intrusion Grid"
    site_logo_right: str = ""
    site_support_text: str = ""
    site_support_image: str = ""
    site_privacy_text: str = ""
    site_privacy_image: str = ""
    site_privacy_image: str = ""
    site_credits_text: str = (
        '2003-%d, <a href="http://%s">The MiG Project</a>'
        % (
            datetime.datetime.now().year,
            "www.migrid.org",
        )
    )
    site_credits_image: str = ""
    site_datasafety_link: str = ""
    site_datasafety_text: str = ""
    site_enable_styles: bool = False
    cert_valid_days = cert_valid_days
    oid_valid_days = oid_valid_days
    oidc_valid_days = oid_valid_days
    generic_valid_days = generic_valid_days

    nordugrid_cert: str | None = None
    nordugrid_key: str | None = None
    nordugrid_proxy: str | None = None

    # non configuration attributes
    config_file: str = ""
    logger_obj: Logger | None = None
    logger: logging.Logger | None = None
    gdp_logger_obj: Logger | None = None
    gdp_logger: logging.Logger | None = None
    auth_logger_obj: Logger | None = None
    auth_logger: logging.Logger | None = None
    log_path: str | None = None
    _divisions: dict[str, SimpleNamespace] = field(default_factory=dict)

    @staticmethod
    def load_config(
        config_path: str | None,
        *,
        verbose: bool = False,
        skip_log: bool = False,
        disable_auth_log: bool = False,
    ) -> "Configuration":
        configuration = Configuration(config_file=config_path)
        if config_path is not None:
            configuration.reload_config(
                config_path,
                verbose=verbose,
                skip_log=skip_log,
                disable_auth_log=disable_auth_log,
            )
        return configuration

    def reload_config(
        self,
        config_path: str,
        *,
        verbose: bool,
        skip_log: bool = False,
        disable_auth_log: bool = False,
    ) -> None:
        if not os.path.isfile(config_path):
            print("""Could not find your configuration file (%s). You might
need to point the MIG_CONF environment to your actual MiGserver.conf
location.""" % config_path)
            raise IOError

        # IMPORTANT: for python 2 and 3 compat config.get string type
        parser = NativeConfigParser()
        parser.read([config_path])

        # Expand all paths once and for all to allow '~' in config paths
        # NB! expanduser does not properly honor seteuid - must force it to
        os.environ["HOME"] = pwd.getpwuid(os.geteuid())[5]

        for key, val in parser.items("GLOBAL"):
            expanded_val = os.path.expanduser(val)
            parser.set("GLOBAL", key, expanded_val)

        try:
            self.log_dir = parser.get("GLOBAL", "log_dir")
            self.logfile = parser.get("GLOBAL", "logfile")
            self.loglevel = parser.get("GLOBAL", "loglevel")
        except:
            # Fall back to file in current dir
            self.log_dir = "."
            self.logfile = "mig.log"
            self.loglevel = "info"

        if skip_log:
            self.log_path = None
        else:
            self.log_path = os.path.join(self.log_dir, self.logfile)
            if verbose:
                print("logging to:", self.log_path, "; level:", self.loglevel)

        # reopen or initialize logger
        if self.logger_obj:
            self.logger_obj.reopen()
        else:
            self.logger_obj = Logger(self.loglevel, logfile=self.log_path)

        logger = self.logger_obj.logger
        assert logger is not None
        self.logger = logger

        # print "logger initialized (level " + logger_obj.loglevel() + ")"
        # logger.debug("logger initialized")

        # Allow section confs included from file
        if parser.has_option("GLOBAL", "include_sections"):
            self.include_sections = parser.get("GLOBAL", "include_sections")
        else:
            # Fall back to config section dir along with actual conf
            if parser.has_option("GLOBAL", "mig_server_home"):
                _config_file_dir = parser.get("GLOBAL", "mig_server_home")
            else:
                _config_file_dir = os.path.dirname(config_path)
            self.include_sections = os.path.join(
                _config_file_dir, mig_conf_section_dirname
            )

        # NOTE: for simplicity we do NOT allow core overrides in GLOBAL and
        #       SITE sections. Especially the options affecting base paths
        #       and service daemons as that might interfere with external
        #       dependencies e.g. in the apache web server.
        no_override_section_options = {
            "GLOBAL": [
                "include_sections",
                "mig_path",
                "mig_server_home",
                "state_path",
                "certs_path",
                "logfile",
                "loglevel",
                "server_fqdn",
                "migserver_public_url",
                "migserver_public_alias_url",
                "migserver_http_url",
                "migserver_https_url",
                "migserver_https_mig_oid_url",
                "migserver_https_ext_oid_url",
                "migserver_https_mig_oidc_url",
                "migserver_https_ext_oidc_url",
                "migserver_https_mig_cert_url",
                "migserver_https_ext_cert_url",
                "migserver_https_sid_url",
                "user_openid_address",
                "user_openid_port",
                "user_openid_key",
                "user_openid_log",
                "user_davs_address",
                "user_davs_port",
                "user_davs_key",
                "user_davs_log",
                "user_sftp_address",
                "user_sftp_port",
                "user_sftp_key",
                "user_sftp_log",
                "user_sftp_subsys_address",
                "user_sftp_subsys_port",
                "user_sftp_subsys_log",
                "user_ftps_address",
                "user_ftps_ctrl_port",
                "user_ftps_pasv_ports",
                "user_ftps_key",
                "user_ftps_log",
            ],
            "SITE": [
                "enable_openid",
                "enable_davs",
                "enable_ftps",
                "enable_sftp",
                "enable_sftp_subsys",
                "enable_crontab",
                "enable_events",
                "enable_notify",
                "enable_imnotify",
                "enable_transfers",
            ],
        }
        self.include_sections = os.path.normpath(self.include_sections)
        if os.path.isdir(self.include_sections):
            msg = "read extra config sections from %s" % self.include_sections
            if verbose:
                print(msg)
            logger.debug(msg)
            for section_filename in os.listdir(self.include_sections):
                # skip dotfiles and non-confs
                if section_filename.startswith("."):
                    continue
                if not section_filename.endswith(".conf"):
                    msg = (
                        "%r is not on required sectionname.conf form"
                        % section_filename
                    )
                    if verbose:
                        print(msg)
                    logger.warning(msg)
                    continue
                section_path = os.path.join(
                    self.include_sections, section_filename
                )
                section = section_filename.replace(".conf", "").upper()
                reject_overrides = []
                if section in no_override_section_options:
                    reject_overrides = no_override_section_options[section]
                    msg = "filter %r section override in %r for %s" % (
                        section,
                        section_filename,
                        reject_overrides,
                    )
                    if verbose:
                        print(msg)
                    logger.debug(msg)
                include_section_contents(
                    logger,
                    parser,
                    section,
                    section_path,
                    verbose,
                    reject_overrides,
                )

        # Mandatory options first

        try:
            self.mig_server_id = parser.get("GLOBAL", "mig_server_id")
            self.mrsl_files_dir = parser.get("GLOBAL", "mrsl_files_dir")
            self.re_files_dir = parser.get("GLOBAL", "re_files_dir")
            self.re_pending_dir = parser.get("GLOBAL", "re_pending_dir")
            self.re_home = parser.get("GLOBAL", "re_home")
            self.grid_stdin = parser.get("GLOBAL", "grid_stdin")
            self.im_notify_stdin = parser.get("GLOBAL", "im_notify_stdin")
            self.gridstat_files_dir = parser.get("GLOBAL", "gridstat_files_dir")
            self.mig_server_home = parser.get("GLOBAL", "mig_server_home")

            # logger.info("grid_stdin = " + self.grid_stdin)

            self.server_fqdn = parser.get("GLOBAL", "server_fqdn")
            self.resource_home = parser.get("GLOBAL", "resource_home")
            self.vgrid_home = parser.get("GLOBAL", "vgrid_home")
            self.vgrid_private_base = parser.get("GLOBAL", "vgrid_private_base")
            self.vgrid_public_base = parser.get("GLOBAL", "vgrid_public_base")
            self.vgrid_files_home = parser.get("GLOBAL", "vgrid_files_home")
            self.resource_pending = parser.get("GLOBAL", "resource_pending")
            self.user_pending = parser.get("GLOBAL", "user_pending")
            self.webserver_home = parser.get("GLOBAL", "webserver_home")
            self.user_home = parser.get("GLOBAL", "user_home")
            self.user_settings = parser.get("GLOBAL", "user_settings")
            self.user_cache = parser.get("GLOBAL", "user_cache")
            self.server_home = parser.get("GLOBAL", "server_home")
            self.smtp_server = parser.get("GLOBAL", "smtp_server")
            self.wwwpublic = parser.get("GLOBAL", "wwwpublic")
            self.architectures = parser.get("GLOBAL", "architectures").split()
            self.scriptlanguages = parser.get(
                "GLOBAL", "scriptlanguages"
            ).split()
            self.jobtypes = parser.get("GLOBAL", "jobtypes").split()
            self.lrmstypes = parser.get("GLOBAL", "lrmstypes").split()
            self.sessid_to_mrsl_link_home = parser.get(
                "GLOBAL", "sessid_to_mrsl_link_home"
            )
            self.mig_system_files = parser.get("GLOBAL", "mig_system_files")
            self.mig_system_storage = parser.get("GLOBAL", "mig_system_storage")
            self.mig_system_run = parser.get("GLOBAL", "mig_system_run")
            self.empty_job_name = parser.get("GLOBAL", "empty_job_name")
            self.migserver_http_url = parser.get("GLOBAL", "migserver_http_url")
            self.sleep_period_for_empty_jobs = parser.get(
                "GLOBAL", "sleep_period_for_empty_jobs"
            )
            self.min_seconds_between_live_update_requests = parser.get(
                "GLOBAL", "min_seconds_between_live_update_requests"
            )
            self.cputime_for_empty_jobs = parser.get(
                "GLOBAL", "cputime_for_empty_jobs"
            )
            self.sleep_secs = parser.get("MONITOR", "sleep_secs")
            self.sleep_update_totals = parser.get(
                "MONITOR", "sleep_update_totals"
            )
            self.slackperiod = parser.get("MONITOR", "slackperiod")
            self.language = parser.get("SETTINGS", "language").split()
            self.submitui = parser.get("SETTINGS", "submitui").split()

            # logger.info("done reading settings from config")

        except Exception as err:
            try:
                self.logger.error("Error in reloading configuration: %s" % err)
            except:
                pass
            raise Exception("Failed to parse configuration: %s" % err)

        # handle structured sections
        self.apply_loaded_config_to_division("TEMPLATES", parser)

        # Remaining options in order of importance - i.e. options needed for
        # later parsing must be parsed and set first.

        if parser.has_option("SITE", "title"):
            self.site_title = parser.get("SITE", "title")
        else:
            self.site_title = "Minimum intrusion Grid"
        if parser.has_option("SITE", "short_title"):
            self.short_title = parser.get("SITE", "short_title")

        if parser.has_option("SITE", "user_interface"):
            self.user_interface = parser.get("SITE", "user_interface").split()
        else:
            self.user_interface = ["V3", "V2", "V4"]

        # Allow gradual transition to new user interface - only new sign ups
        if parser.has_option("SITE", "new_user_default_ui"):
            self.new_user_default_ui = parser.get(
                "SITE", "new_user_default_ui"
            ).strip()
        elif self.new_user_default_ui == keyword_auto and self.user_interface:
            # an explicit default ui value for new users was not specified so
            # use the first entry in supported user interfaces as a fallback
            self.new_user_default_ui = self.user_interface[0]
        else:
            print("No usable value supplied for default new user ui version.")
            raise IOError

        if parser.has_option("GLOBAL", "state_path"):
            self.state_path = parser.get("GLOBAL", "state_path")
        if parser.has_option("GLOBAL", "mig_path"):
            self.mig_path = parser.get("GLOBAL", "mig_path")
        if parser.has_option("GLOBAL", "certs_path"):
            self.certs_path = parser.get("GLOBAL", "certs_path")

        # NOTE: site user DB is migrated from mig_server_home to user_db_home
        #       in state, with legacy fall-back in the default_db_path helper.
        if parser.has_option("GLOBAL", "user_db_home"):
            self.user_db_home = parser.get("GLOBAL", "user_db_home")
        else:
            self.user_db_home = os.path.join(self.state_path, "user_db_home")

        if parser.has_option("GLOBAL", "admin_list"):
            # Parse semi-colon separated list of admins with optional spaces
            admins = parser.get("GLOBAL", "admin_list")
            self.admin_list = [admin.strip() for admin in admins.split(",")]
        if parser.has_option("GLOBAL", "admin_email"):
            self.admin_email = parser.get("GLOBAL", "admin_email")
        else:
            fqdn = "localhost"
            user = "mig"
            try:
                fqdn = socket.getfqdn()
                user = os.environ["USER"]
            except:
                pass
            self.admin_email = "%s@%s" % (user, fqdn)
        # Let support_email be optional with fallback to admin_email
        if parser.has_option("GLOBAL", "support_email"):
            self.support_email = parser.get("GLOBAL", "support_email")
        if not self.support_email:
            self.support_email = self.admin_email

        if parser.has_option("GLOBAL", "ca_fqdn"):
            self.ca_fqdn = parser.get("GLOBAL", "ca_fqdn")
        if parser.has_option("GLOBAL", "ca_smtp"):
            self.ca_smtp = parser.get("GLOBAL", "ca_smtp")
        if parser.has_option("GLOBAL", "ca_user"):
            self.ca_user = parser.get("GLOBAL", "ca_user")

        if parser.has_option("GLOBAL", "migserver_public_url"):
            self.migserver_public_url = parser.get(
                "GLOBAL", "migserver_public_url"
            )
        if parser.has_option("GLOBAL", "migserver_public_alias_url"):
            self.migserver_public_alias_url = parser.get(
                "GLOBAL", "migserver_public_alias_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_mig_cert_url"):
            self.migserver_https_mig_cert_url = parser.get(
                "GLOBAL", "migserver_https_mig_cert_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_ext_cert_url"):
            self.migserver_https_ext_cert_url = parser.get(
                "GLOBAL", "migserver_https_ext_cert_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_mig_oid_url"):
            self.migserver_https_mig_oid_url = parser.get(
                "GLOBAL", "migserver_https_mig_oid_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_ext_oid_url"):
            self.migserver_https_ext_oid_url = parser.get(
                "GLOBAL", "migserver_https_ext_oid_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_mig_oidc_url"):
            self.migserver_https_mig_oidc_url = parser.get(
                "GLOBAL", "migserver_https_mig_oidc_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_ext_oidc_url"):
            self.migserver_https_ext_oidc_url = parser.get(
                "GLOBAL", "migserver_https_ext_oidc_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_sid_url"):
            self.migserver_https_sid_url = parser.get(
                "GLOBAL", "migserver_https_sid_url"
            )
        if parser.has_option("GLOBAL", "migserver_https_url"):
            self.migserver_https_url = parser.get(
                "GLOBAL", "migserver_https_url"
            )
        else:
            # NOTE: fall back to SIDURL/public/ for anon https access
            if self.migserver_https_sid_url:
                self.migserver_https_url = os.path.join(
                    self.migserver_https_sid_url, "public"
                )

        # More paths mainly for optional components

        if parser.has_option("GLOBAL", "mig_code_base"):
            self.mig_code_base = parser.get("GLOBAL", "mig_code_base")
        else:
            self.mig_code_base = os.path.dirname(
                self.mig_server_home.rstrip(os.sep)
            )
        if parser.has_option("GLOBAL", "events_home"):
            self.events_home = parser.get("GLOBAL", "events_home")
        if parser.has_option("GLOBAL", "twofactor_home"):
            self.twofactor_home = parser.get("GLOBAL", "twofactor_home")
        if parser.has_option("GLOBAL", "gdp_home"):
            self.gdp_home = parser.get("GLOBAL", "gdp_home")
        if parser.has_option("GLOBAL", "workflows_home"):
            self.workflows_home = parser.get("GLOBAL", "workflows_home")
        if parser.has_option("GLOBAL", "workflows_db_home"):
            self.workflows_db_home = parser.get("GLOBAL", "workflows_db_home")
        if parser.has_option("GLOBAL", "notify_home"):
            self.notify_home = parser.get("GLOBAL", "notify_home")
        if parser.has_option("GLOBAL", "freeze_home"):
            self.freeze_home = parser.get("GLOBAL", "freeze_home")
        if parser.has_option("GLOBAL", "freeze_tape"):
            self.freeze_tape = parser.get("GLOBAL", "freeze_tape")
        if parser.has_option("GLOBAL", "user_messages"):
            self.user_messages = parser.get("GLOBAL", "user_messages")
        if parser.has_option("GLOBAL", "sharelink_home"):
            self.sharelink_home = parser.get("GLOBAL", "sharelink_home")
        if parser.has_option("GLOBAL", "seafile_mount"):
            self.seafile_mount = parser.get("GLOBAL", "seafile_mount")
        if parser.has_option("GLOBAL", "openid_store"):
            self.openid_store = parser.get("GLOBAL", "openid_store")
        if parser.has_option("GLOBAL", "sitestats_home"):
            self.sitestats_home = parser.get("GLOBAL", "sitestats_home")
        if parser.has_option("GLOBAL", "quota_home"):
            self.quota_home = parser.get("GLOBAL", "quota_home")
        if parser.has_option("GLOBAL", "accounting_home"):
            self.accounting_home = parser.get("GLOBAL", "accounting_home")
        if parser.has_option("GLOBAL", "jupyter_mount_files_dir"):
            self.jupyter_mount_files_dir = parser.get(
                "GLOBAL", "jupyter_mount_files_dir"
            )
        if parser.has_option("GLOBAL", "sessid_to_jupyter_mount_link_home"):
            self.sessid_to_jupyter_mount_link_home = parser.get(
                "GLOBAL", "sessid_to_jupyter_mount_link_home"
            )

        # Component settings
        """

        """
        if parser.has_option("SITE", "enable_migadmin"):
            self.site_enable_migadmin = parser.getboolean(
                "SITE", "enable_migadmin"
            )
        if parser.has_option("SITE", "migadmin_view_access"):
            self.site_migadmin_view_access = parser.get(
                "SITE", "migadmin_view_access"
            ).split()
        if parser.has_option("SITE", "migadmin_act_access"):
            self.site_migadmin_act_access = parser.get(
                "SITE", "migadmin_act_access"
            ).split()

        # NOTE: Peers are disabled by default and not exposed for GDP, yet.
        #       One may still set it enabled and set peers_mandatory to require
        #       users to provide peer info for manual verification by site
        #       operators. Either with e.g. peers_explicit_fields = email or
        #       with the legacy style use of the Comment textarea.
        if parser.has_option("SITE", "enable_peers"):
            self.site_enable_peers = parser.getboolean("SITE", "enable_peers")

        if self.site_enable_peers:
            if parser.has_option("SITE", "peers_mandatory"):
                self.site_peers_mandatory = parser.getboolean(
                    "SITE", "peers_mandatory"
                )
            if parser.has_option("SITE", "peers_explicit_fields"):
                self.site_peers_explicit_fields = parser.get(
                    "SITE", "peers_explicit_fields"
                ).split()
        else:
            self.site_peers_mandatory = False
            self.site_peers_explicit_fields = []

        if parser.has_option("SITE", "peers_contact_hint"):
            self.site_peers_contact_hint = parser.get(
                "SITE", "peers_contact_hint"
            )

        if parser.has_option("SITE", "enable_jobs"):
            self.site_enable_jobs = parser.getboolean("SITE", "enable_jobs")

        if parser.has_option("SITE", "enable_resources"):
            self.site_enable_resources = parser.getboolean(
                "SITE", "enable_resources"
            )

        if parser.has_option("GLOBAL", "user_monitor_log"):
            self.user_monitor_log = parser.get("GLOBAL", "user_monitor_log")

        if parser.has_option("SITE", "enable_workflows"):
            self.site_enable_workflows = parser.getboolean(
                "SITE", "enable_workflows"
            )

        if parser.has_option("SITE", "enable_workflow_history"):
            self.site_enable_workflow_history = parser.getboolean(
                "SITE", "enable_workflow_history"
            )

        if parser.has_option("SITE", "enable_events"):
            self.site_enable_events = parser.getboolean("SITE", "enable_events")
        if parser.has_option("GLOBAL", "user_events_log"):
            self.user_events_log = parser.get("GLOBAL", "user_events_log")
        if parser.has_option("SITE", "enable_sftp"):
            self.site_enable_sftp = parser.getboolean("SITE", "enable_sftp")
        if parser.has_option("SITE", "enable_sftp_subsys"):
            self.site_enable_sftp_subsys = parser.getboolean(
                "SITE", "enable_sftp_subsys"
            )
        if parser.has_option("GLOBAL", "user_sftp_address"):
            self.user_sftp_address = parser.get("GLOBAL", "user_sftp_address")
        if parser.has_option("GLOBAL", "user_sftp_port"):
            self.user_sftp_port = parser.getint("GLOBAL", "user_sftp_port")
        if parser.has_option("GLOBAL", "user_sftp_key"):
            self.user_sftp_key = parser.get("GLOBAL", "user_sftp_key")
        if parser.has_option("GLOBAL", "user_sftp_key_pub"):
            self.user_sftp_key_pub = parser.get("GLOBAL", "user_sftp_key_pub")
        if parser.has_option("GLOBAL", "user_sftp_key_md5"):
            fingerprint = expand_external_sources(
                logger, parser.get("GLOBAL", "user_sftp_key_md5")
            )
            self.user_sftp_key_md5 = fingerprint
        if parser.has_option("GLOBAL", "user_sftp_key_sha256"):
            fingerprint = expand_external_sources(
                logger, parser.get("GLOBAL", "user_sftp_key_sha256")
            )
            self.user_sftp_key_sha256 = fingerprint
        if parser.has_option("GLOBAL", "user_sftp_key_from_dns"):
            self.user_sftp_key_from_dns = parser.getboolean(
                "GLOBAL", "user_sftp_key_from_dns"
            )
        if parser.has_option("GLOBAL", "user_sftp_auth"):
            self.user_sftp_auth = parser.get("GLOBAL", "user_sftp_auth").split()
        if parser.has_option("GLOBAL", "user_sftp_alias"):
            self.user_sftp_alias = parser.get("GLOBAL", "user_sftp_alias")
        if parser.has_option("GLOBAL", "user_sftp_log"):
            self.user_sftp_log = parser.get("GLOBAL", "user_sftp_log")
        # Use any configured packet size values or fall back to emperically
        # decided values from a fast network.
        if parser.has_option("GLOBAL", "user_sftp_window_size"):
            self.user_sftp_window_size = parser.getint(
                "GLOBAL", "user_sftp_window_size"
            )
        if not (16 * 1024 < self.user_sftp_window_size < 128 * 2**20):
            # Default to 16M if unset or too high
            self.user_sftp_window_size = 16 * 2**20
        if parser.has_option("GLOBAL", "user_sftp_max_packet_size"):
            self.user_sftp_max_packet_size = parser.getint(
                "GLOBAL", "user_sftp_max_packet_size"
            )
        if not (1024 < self.user_sftp_max_packet_size < 2**19):
            # Default to 512K if unset or above valid max
            self.user_sftp_max_packet_size = 512 * 2**10
        if parser.has_option("GLOBAL", "user_sftp_max_sessions"):
            self.user_sftp_max_sessions = parser.getint(
                "GLOBAL", "user_sftp_max_sessions"
            )
        # NOTE: we need all sftp and sftpsubsys conf parsing done in next part
        if parser.has_option("GLOBAL", "user_sftp_subsys_address"):
            self.user_sftp_subsys_address = parser.get(
                "GLOBAL", "user_sftp_subsys_address"
            )
        if parser.has_option("GLOBAL", "user_sftp_subsys_port"):
            self.user_sftp_subsys_port = parser.getint(
                "GLOBAL", "user_sftp_subsys_port"
            )
        if parser.has_option("GLOBAL", "user_sftp_subsys_log"):
            self.user_sftp_subsys_log = parser.get(
                "GLOBAL", "user_sftp_subsys_log"
            )
        if parser.has_option("GLOBAL", "user_sftp_show_address"):
            self.user_sftp_show_address = parser.get(
                "GLOBAL", "user_sftp_show_address"
            )
        elif self.site_enable_sftp_subsys and self.user_sftp_subsys_address:
            self.user_sftp_show_address = self.user_sftp_subsys_address
        elif self.site_enable_sftp and self.user_sftp_address:
            self.user_sftp_show_address = self.user_sftp_address
        else:
            # address may be empty to use all interfaces - then use FQDN
            self.user_sftp_show_address = self.server_fqdn

        if parser.has_option("GLOBAL", "user_sftp_show_port"):
            self.user_sftp_show_port = parser.getint(
                "GLOBAL", "user_sftp_show_port"
            )
        elif self.site_enable_sftp_subsys and self.user_sftp_subsys_port:
            self.user_sftp_show_port = self.user_sftp_subsys_port
        elif self.site_enable_sftp and self.user_sftp_port:
            self.user_sftp_show_port = self.user_sftp_port

        if parser.has_option("SITE", "enable_davs"):
            self.site_enable_davs = parser.getboolean("SITE", "enable_davs")

        if parser.has_option("SITE", "enable_davs_legacy_tls"):
            self.site_enable_davs_legacy_tls = parser.getboolean(
                "SITE", "enable_davs_legacy_tls"
            )

        if parser.has_option("SITE", "enable_ftps_legacy_tls"):
            self.site_enable_ftps_legacy_tls = parser.getboolean(
                "SITE", "enable_ftps_legacy_tls"
            )
        if parser.has_option("GLOBAL", "user_davs_address"):
            self.user_davs_address = parser.get("GLOBAL", "user_davs_address")
        if parser.has_option("GLOBAL", "user_davs_port"):
            self.user_davs_port = parser.getint("GLOBAL", "user_davs_port")
        if parser.has_option("GLOBAL", "user_davs_show_address"):
            self.user_davs_show_address = parser.get(
                "GLOBAL", "user_davs_show_address"
            )
        elif self.user_davs_address:
            self.user_davs_show_address = self.user_davs_address
        else:
            # address may be empty to use all interfaces - then use FQDN
            self.user_davs_show_address = self.server_fqdn
        if parser.has_option("GLOBAL", "user_davs_show_port"):
            self.user_davs_show_port = parser.getint(
                "GLOBAL", "user_davs_show_port"
            )
        else:
            self.user_davs_show_port = self.user_davs_port
        if parser.has_option("GLOBAL", "user_davs_key"):
            self.user_davs_key = parser.get("GLOBAL", "user_davs_key")
        if parser.has_option("GLOBAL", "user_davs_key_sha256"):
            fingerprint = expand_external_sources(
                logger, parser.get("GLOBAL", "user_davs_key_sha256")
            )
            self.user_davs_key_sha256 = fingerprint
        if parser.has_option("GLOBAL", "user_davs_auth"):
            self.user_davs_auth = parser.get("GLOBAL", "user_davs_auth").split()
        if parser.has_option("GLOBAL", "user_davs_alias"):
            self.user_davs_alias = parser.get("GLOBAL", "user_davs_alias")
        if parser.has_option("GLOBAL", "user_davs_log"):
            self.user_davs_log = parser.get("GLOBAL", "user_davs_log")
        if parser.has_option("SITE", "enable_ftps"):
            self.site_enable_ftps = parser.getboolean("SITE", "enable_ftps")
        if parser.has_option("GLOBAL", "user_ftps_address"):
            self.user_ftps_address = parser.get("GLOBAL", "user_ftps_address")
        if parser.has_option("GLOBAL", "user_ftps_ctrl_port"):
            self.user_ftps_ctrl_port = parser.getint(
                "GLOBAL", "user_ftps_ctrl_port"
            )
        if parser.has_option("GLOBAL", "user_ftps_pasv_ports"):
            text_range = parser.get("GLOBAL", "user_ftps_pasv_ports")
            parts = text_range.split(":", 2)
            if parts[1:]:
                self.user_ftps_pasv_ports = list(
                    range(int(parts[0]), int(parts[1]))
                )
            else:
                self.logger.warning(
                    "Ignore invalid user_ftps_pasv_ports: %s" % text_range
                )
        if parser.has_option("GLOBAL", "user_ftps_show_address"):
            self.user_ftps_show_address = parser.get(
                "GLOBAL", "user_ftps_show_address"
            )
        elif self.user_ftps_address:
            self.user_ftps_show_address = self.user_ftps_address
        else:
            # address may be empty to use all interfaces - then use FQDN
            self.user_ftps_show_address = self.server_fqdn
        if parser.has_option("GLOBAL", "user_ftps_show_ctrl_port"):
            self.user_ftps_show_ctrl_port = parser.getint(
                "GLOBAL", "user_ftps_show_ctrl_port"
            )
        else:
            self.user_ftps_show_ctrl_port = self.user_ftps_ctrl_port
        if parser.has_option("GLOBAL", "user_ftps_key"):
            self.user_ftps_key = parser.get("GLOBAL", "user_ftps_key")
        if parser.has_option("GLOBAL", "user_ftps_key_sha256"):
            fingerprint = expand_external_sources(
                logger, parser.get("GLOBAL", "user_ftps_key_sha256")
            )
            self.user_ftps_key_sha256 = fingerprint
        if parser.has_option("GLOBAL", "user_ftps_auth"):
            self.user_ftps_auth = parser.get("GLOBAL", "user_ftps_auth").split()
        if parser.has_option("GLOBAL", "user_ftps_alias"):
            self.user_ftps_alias = parser.get("GLOBAL", "user_ftps_alias")
        if parser.has_option("GLOBAL", "user_ftps_log"):
            self.user_ftps_log = parser.get("GLOBAL", "user_ftps_log")

        # NOTE: prioritized order based on performance and robustness.
        #       Needed by duplicati and storage protocols setup below.
        prio_storage_protos = []
        if self.site_enable_sftp_subsys or self.site_enable_sftp:
            prio_storage_protos.append("sftp")
        if self.site_enable_ftps:
            prio_storage_protos.append("ftps")
        if self.site_enable_davs:
            prio_storage_protos.append("davs")

        if parser.has_option("SITE", "enable_seafile"):
            self.site_enable_seafile = parser.getboolean(
                "SITE", "enable_seafile"
            )
        if parser.has_option("GLOBAL", "user_seahub_url"):
            self.user_seahub_url = parser.get("GLOBAL", "user_seahub_url")

        self.user_seareg_url = os.path.join(
            self.user_seahub_url, "accounts", "register", ""
        )
        if parser.has_option("GLOBAL", "user_seafile_url"):
            self.user_seafile_url = parser.get("GLOBAL", "user_seafile_url")
        else:
            self.user_seafile_url = os.path.join(
                self.migserver_https_sid_url, "seafile"
            )
        if parser.has_option("GLOBAL", "user_seafile_auth"):
            self.user_seafile_auth = parser.get(
                "GLOBAL", "user_seafile_auth"
            ).split()
        if parser.has_option("GLOBAL", "user_seafile_alias"):
            self.user_seafile_alias = parser.get("GLOBAL", "user_seafile_alias")
        if parser.has_option("GLOBAL", "user_seafile_local_instance"):
            self.user_seafile_local_instance = parser.getboolean(
                "GLOBAL", "user_seafile_local_instance"
            )
        if parser.has_option("GLOBAL", "user_seafile_ro_access"):
            self.user_seafile_ro_access = parser.getboolean(
                "GLOBAL", "user_seafile_ro_access"
            )
        if parser.has_option("SITE", "enable_duplicati"):
            self.site_enable_duplicati = parser.getboolean(
                "SITE", "enable_duplicati"
            )
        if parser.has_option("GLOBAL", "user_duplicati_protocols"):
            allowed_protos = prio_storage_protos
            plain_val = parser.get("GLOBAL", "user_duplicati_protocols")
            protos = [i for i in plain_val.split() if i]
            # Append missing supported protocols for AUTO and filter invalid
            if keyword_auto in protos:
                protos = [i for i in protos if i != keyword_auto] + [
                    i for i in allowed_protos if i not in protos
                ]
            valid_protos = [i for i in protos if i in allowed_protos]
            if protos != valid_protos:
                invalid_protos = [i for i in protos if i not in valid_protos]
                self.logger.warning(
                    "invalid duplicati_protocol value(s): %s"
                    % ", ".join(invalid_protos)
                )
            self.user_duplicati_protocols = valid_protos
        else:
            self.user_duplicati_protocols = prio_storage_protos
        if parser.has_option("SITE", "enable_cloud"):
            self.site_enable_cloud = parser.getboolean("SITE", "enable_cloud")
        if parser.has_option("GLOBAL", "user_cloud_console_access"):
            self.user_cloud_console_access = parser.get(
                "GLOBAL", "user_cloud_console_access"
            ).split()
        if parser.has_option("GLOBAL", "user_cloud_ssh_auth"):
            self.user_cloud_ssh_auth = parser.get(
                "GLOBAL", "user_cloud_ssh_auth"
            ).split()
        if parser.has_option("GLOBAL", "user_cloud_alias"):
            self.user_cloud_alias = parser.get("GLOBAL", "user_cloud_alias")
        if parser.has_option("SITE", "enable_gravatars"):
            self.site_enable_gravatars = parser.getboolean(
                "SITE", "enable_gravatars"
            )
        # Whether to enforce account expire strictly in IO daemons
        if parser.has_option("SITE", "io_account_expire"):
            self.site_io_account_expire = parser.getboolean(
                "SITE", "io_account_expire"
            )
        if parser.has_option("SITE", "enable_twofactor"):
            self.site_enable_twofactor = parser.getboolean(
                "SITE", "enable_twofactor"
            )
        if parser.has_option("SITE", "twofactor_mandatory_protos"):
            self.site_twofactor_mandatory_protos = parser.get(
                "SITE", "twofactor_mandatory_protos"
            ).split()
        if parser.has_option("SITE", "twofactor_strict_address"):
            self.site_twofactor_strict_address = parser.getboolean(
                "SITE", "twofactor_strict_address"
            )

        auth_apps = []
        if parser.has_option("SITE", "twofactor_auth_apps"):
            auth_apps = parser.get("SITE", "twofactor_auth_apps").split()
            auth_apps = [
                i for i in auth_apps if i in default_twofactor_auth_apps
            ]
        if auth_apps:
            self.site_twofactor_auth_apps = auth_apps
        else:
            self.site_twofactor_auth_apps = default_twofactor_auth_apps.keys()
        if parser.has_option("SITE", "enable_crontab"):
            self.site_enable_crontab = parser.getboolean(
                "SITE", "enable_crontab"
            )
        if parser.has_option("GLOBAL", "user_cron_log"):
            self.user_cron_log = parser.get("GLOBAL", "user_cron_log")
        if parser.has_option("SITE", "enable_janitor"):
            self.site_enable_janitor = parser.getboolean(
                "SITE", "enable_janitor"
            )
        if parser.has_option("GLOBAL", "user_janitor_log"):
            self.user_janitor_log = parser.get("GLOBAL", "user_janitor_log")
        if parser.has_option("SITE", "enable_notify"):
            self.site_enable_notify = parser.getboolean("SITE", "enable_notify")
        if parser.has_option("SITE", "enable_imnotify"):
            self.site_enable_imnotify = parser.getboolean(
                "SITE", "enable_imnotify"
            )
        if parser.has_option("GLOBAL", "user_imnotify_address"):
            self.user_imnotify_address = expand_external_sources(
                logger, parser.get("GLOBAL", "user_imnotify_address")
            )
        if parser.has_option("GLOBAL", "user_imnotify_port"):
            self.user_imnotify_port = parser.getint(
                "GLOBAL", "user_imnotify_port"
            )
        if parser.has_option("GLOBAL", "user_imnotify_channel"):
            self.user_imnotify_channel = expand_external_sources(
                logger, parser.get("GLOBAL", "user_imnotify_channel")
            )
        if parser.has_option("GLOBAL", "user_imnotify_username"):
            self.user_imnotify_username = expand_external_sources(
                logger, parser.get("GLOBAL", "user_imnotify_username")
            )
        if parser.has_option("GLOBAL", "user_imnotify_password"):
            self.user_imnotify_password = expand_external_sources(
                logger, parser.get("GLOBAL", "user_imnotify_password")
            )
        if parser.has_option("GLOBAL", "user_imnotify_log"):
            self.user_imnotify_log = parser.get("GLOBAL", "user_imnotify_log")
        if parser.has_option("SITE", "enable_user_messages"):
            self.site_enable_user_messages = parser.getboolean(
                "SITE", "enable_user_messages"
            )
        if parser.has_option("GLOBAL", "user_chkuserroot_log"):
            self.user_chkuserroot_log = parser.get(
                "GLOBAL", "user_chkuserroot_log"
            )
        if parser.has_option("GLOBAL", "user_chksidroot_log"):
            self.user_chksidroot_log = parser.get(
                "GLOBAL", "user_chksidroot_log"
            )
        if parser.has_option("SITE", "enable_openid"):
            self.site_enable_openid = parser.getboolean("SITE", "enable_openid")
        if parser.has_option("SITE", "enable_openid_legacy_tls"):
            self.site_enable_openid_legacy_tls = parser.getboolean(
                "SITE", "enable_openid_legacy_tls"
            )
        if parser.has_option("GLOBAL", "user_openid_address"):
            self.user_openid_address = parser.get(
                "GLOBAL", "user_openid_address"
            )
        if parser.has_option("GLOBAL", "user_openid_port"):
            self.user_openid_port = parser.getint("GLOBAL", "user_openid_port")
        if parser.has_option("GLOBAL", "user_openid_show_address"):
            self.user_openid_show_address = parser.get(
                "GLOBAL", "user_openid_show_address"
            )
        elif self.user_openid_address:
            self.user_openid_show_address = self.user_openid_address
        else:
            # address may be empty to use all interfaces - then use FQDN
            self.user_openid_show_address = self.server_fqdn
        if parser.has_option("GLOBAL", "user_openid_show_port"):
            self.user_openid_show_port = parser.getint(
                "GLOBAL", "user_openid_show_port"
            )
        else:
            self.user_openid_show_port = self.user_openid_port
        if parser.has_option("GLOBAL", "user_openid_key"):
            self.user_openid_key = parser.get("GLOBAL", "user_openid_key")
        if parser.has_option("GLOBAL", "user_openid_auth"):
            self.user_openid_auth = parser.get(
                "GLOBAL", "user_openid_auth"
            ).split()
        if parser.has_option("GLOBAL", "user_openid_alias"):
            self.user_openid_alias = parser.get("GLOBAL", "user_openid_alias")
        if parser.has_option("GLOBAL", "user_openid_log"):
            self.user_openid_log = parser.get("GLOBAL", "user_openid_log")
        if parser.has_option("GLOBAL", "user_openid_enforce_expire"):
            self.user_openid_enforce_expire = parser.getboolean(
                "GLOBAL", "user_openid_enforce_expire"
            )
        if parser.has_option("GLOBAL", "user_mig_oid_title"):
            self.user_mig_oid_title = parser.get("GLOBAL", "user_mig_oid_title")
        else:
            self.user_mig_oid_title = self.short_title
        if parser.has_option("GLOBAL", "user_mig_oid_provider"):
            self.user_mig_oid_provider = parser.get(
                "GLOBAL", "user_mig_oid_provider"
            )
        if parser.has_option("GLOBAL", "user_mig_oid_provider_alias"):
            self.user_mig_oid_provider_alias = parser.get(
                "GLOBAL", "user_mig_oid_provider_alias"
            )
        if parser.has_option("GLOBAL", "user_ext_oid_title"):
            self.user_ext_oid_title = parser.get("GLOBAL", "user_ext_oid_title")
        else:
            self.user_ext_oid_title = "External"
        if parser.has_option("GLOBAL", "user_ext_oid_provider"):
            self.user_ext_oid_provider = parser.get(
                "GLOBAL", "user_ext_oid_provider"
            )
        if parser.has_option("GLOBAL", "user_openid_providers"):
            self.user_openid_providers = parser.get(
                "GLOBAL", "user_openid_providers"
            ).split()
        else:
            providers = [
                i
                for i in [
                    self.user_mig_oid_provider,
                    self.user_mig_oid_provider_alias,
                    self.user_ext_oid_provider,
                ]
                if i
            ]
            self.user_openid_providers = providers
        if parser.has_option("GLOBAL", "user_mig_oidc_title"):
            self.user_mig_oidc_title = parser.get(
                "GLOBAL", "user_mig_oid_title"
            )
        elif self.user_mig_oid_title:
            # Fall back to oid title
            self.user_mig_oidc_title = self.user_mig_oid_title
        else:
            self.user_mig_oidc_title = self.short_title
        if parser.has_option("GLOBAL", "user_ext_oidc_title"):
            self.user_ext_oidc_title = parser.get(
                "GLOBAL", "user_ext_oidc_title"
            )
        elif self.user_ext_oid_title:
            # Fall back to oid title
            self.user_ext_oidc_title = self.user_ext_oid_title
        else:
            self.user_ext_oidc_title = "External"
        if parser.has_option("GLOBAL", "user_mig_oidc_provider"):
            self.user_mig_oidc_provider = parser.get(
                "GLOBAL", "user_mig_oidc_provider"
            )
        if parser.has_option("GLOBAL", "user_ext_oidc_provider"):
            self.user_ext_oidc_provider = parser.get(
                "GLOBAL", "user_ext_oidc_provider"
            )
        if parser.has_option("GLOBAL", "user_openidconnect_providers"):
            self.user_openidconnect_providers = parser.get(
                "GLOBAL", "user_openidconnect_providers"
            ).split()
        else:
            providers = [
                i
                for i in [
                    self.user_mig_oidc_provider,
                    self.user_ext_oidc_provider,
                ]
                if i
            ]
            self.user_openidconnect_providers = providers
        if parser.has_option("GLOBAL", "user_ext_oidc_issuer"):
            self.user_ext_oidc_issuer = parser.get(
                "GLOBAL", "user_ext_oidc_issuer"
            )
        if parser.has_option("GLOBAL", "user_ext_oidc_audience"):
            self.user_ext_oidc_audience = parser.get(
                "GLOBAL", "user_ext_oidc_audience"
            )
        if parser.has_option("GLOBAL", "user_mig_cert_title"):
            self.user_mig_cert_title = parser.get(
                "GLOBAL", "user_mig_cert_title"
            )
        else:
            self.user_mig_cert_title = self.short_title
        if parser.has_option("GLOBAL", "user_ext_cert_title"):
            self.user_ext_cert_title = parser.get(
                "GLOBAL", "user_ext_cert_title"
            )
        else:
            self.user_ext_cert_title = "External"
        if parser.has_option("SITE", "enable_sshmux"):
            self.site_enable_sshmux = parser.getboolean("SITE", "enable_sshmux")
        if parser.has_option("GLOBAL", "user_sshmux_log"):
            self.user_sshmux_log = parser.get("GLOBAL", "user_sshmux_log")
        if parser.has_option("GLOBAL", "user_shared_dhparams"):
            self.user_shared_dhparams = parser.get(
                "GLOBAL", "user_shared_dhparams"
            )
        if parser.has_option("GLOBAL", "user_quota_log"):
            self.user_quota_log = parser.get("GLOBAL", "user_quota_log")
        if parser.has_option("GLOBAL", "user_accounting_log"):
            self.user_accounting_log = parser.get(
                "GLOBAL", "user_accounting_log"
            )
        if parser.has_option("GLOBAL", "public_key_file"):
            self.public_key_file = parser.get("GLOBAL", "public_key_file")
        if parser.has_option("GLOBAL", "smtp_sender"):
            self.smtp_sender = parser.get("GLOBAL", "smtp_sender")
        # Default to mig-user at server FQDN if unset or empty (default)
        if not self.smtp_sender:
            self.smtp_sender = "%s Server <%s@%s>" % (
                self.short_title,
                os.environ.get("USER", "mig"),
                self.server_fqdn,
            )
        if parser.has_option("GLOBAL", "smtp_send_as_user"):
            self.smtp_send_as_user = parser.getboolean(
                "GLOBAL", "smtp_send_as_user"
            )
        else:
            self.smtp_send_as_user = False
        if parser.has_option("GLOBAL", "smtp_reply_to"):
            self.smtp_reply_to = parser.get("GLOBAL", "smtp_reply_to")
        else:
            self.smtp_reply_to = "Do NOT reply <no-reply@%s>" % self.server_fqdn
        if parser.has_option("GLOBAL", "notify_protocols"):
            self.notify_protocols = parser.get(
                "GLOBAL", "notify_protocols"
            ).split()

        if parser.has_option("GLOBAL", "storage_protocols"):
            allowed_protos = prio_storage_protos
            plain_val = parser.get("GLOBAL", "storage_protocols")
            protos = [i for i in plain_val.split() if i]
            # Append missing supported protocols for AUTO and filter invalid
            if keyword_auto in protos:
                protos = [i for i in protos if i != keyword_auto] + [
                    i for i in allowed_protos if i not in protos
                ]
            valid_protos = [i for i in protos if i in allowed_protos]
            if protos != valid_protos:
                invalid_protos = [i for i in protos if i not in valid_protos]
                self.logger.warning(
                    "invalid storage_protocols value(s): %s"
                    % ", ".join(invalid_protos)
                )
            self.storage_protocols = valid_protos
        else:
            self.storage_protocols = prio_storage_protos

        if parser.has_option("GLOBAL", "wwwserve_max_bytes"):
            self.wwwserve_max_bytes = parser.getint(
                "GLOBAL", "wwwserve_max_bytes"
            )

        if parser.has_option("SITE", "enable_jupyter"):
            self.site_enable_jupyter = parser.getboolean(
                "SITE", "enable_jupyter"
            )

        self.jupyter_services = []
        # Load generated jupyter sections
        for section in parser.sections():
            if section.startswith("JUPYTER_"):
                # Allow service_desc to be a file that should be read
                if parser.has_option(section, "service_desc"):
                    content = expand_external_sources(
                        logger, parser.get(section, "service_desc")
                    )
                    parser.set(section, "service_desc", content)

                self.jupyter_services.append(
                    {
                        option: parser.get(section, option)
                        for option in parser.options(section)
                    }
                )

        self.cloud_services = []
        # List of service options with default and override map
        override_map_keys = [
            "service_user",
            "service_max_user_instances",
            "service_image_alias",
            "service_allowed_images",
            "service_flavor_id",
            "service_key_id",
            "service_network_id",
            "service_sec_group_id",
            "service_floating_network_id",
            "service_availability_zone",
            "service_jumphost_address",
            "service_jumphost_user",
            "service_jumphost_key",
        ]
        # Load generated cloud sections
        for section in parser.sections():
            if section.startswith("CLOUD_"):
                # Allow service_desc to be a file that should be read
                if parser.has_option(section, "service_desc"):
                    content = expand_external_sources(
                        logger, parser.get(section, "service_desc")
                    )
                    parser.set(section, "service_desc", content)

                service = {
                    option: parser.get(section, option)
                    for option in parser.options(section)
                }
                # Parse all sections with default and map override using
                # a semi-colon separated list of key=val pairs
                for name in override_map_keys:
                    raw_val = service.get("%s_map" % name, "")
                    map_parts = raw_val.split(";")
                    entry_pairs = [
                        i.split("=", 1) for i in map_parts if i.find("=") != -1
                    ]
                    entry_map = dict(entry_pairs)
                    service["%s_map" % name] = entry_map
                self.cloud_services.append(service)

        if parser.has_option("GLOBAL", "vgrid_owners"):
            self.vgrid_owners = parser.get("GLOBAL", "vgrid_owners")
        if parser.has_option("GLOBAL", "vgrid_members"):
            self.vgrid_members = parser.get("GLOBAL", "vgrid_members")
        if parser.has_option("GLOBAL", "vgrid_resources"):
            self.vgrid_resources = parser.get("GLOBAL", "vgrid_resources")
        if parser.has_option("GLOBAL", "vgrid_triggers"):
            self.vgrid_triggers = parser.get("GLOBAL", "vgrid_triggers")
        if parser.has_option("GLOBAL", "vgrid_settings"):
            self.vgrid_settings = parser.get("GLOBAL", "vgrid_settings")
        if parser.has_option("GLOBAL", "vgrid_sharelinks"):
            self.vgrid_sharelinks = parser.get("GLOBAL", "vgrid_sharelinks")
        if parser.has_option("GLOBAL", "vgrid_monitor"):
            self.vgrid_monitor = parser.get("GLOBAL", "vgrid_monitor")
        # Needed for read-only vgrids, but optional
        if parser.has_option("GLOBAL", "vgrid_files_readonly"):
            self.vgrid_files_readonly = parser.get(
                "GLOBAL", "vgrid_files_readonly"
            )
        if parser.has_option("GLOBAL", "vgrid_files_writable"):
            self.vgrid_files_writable = parser.get(
                "GLOBAL", "vgrid_files_writable"
            )

        # logger.debug('starting scheduler options')

        if parser.has_option("SCHEDULER", "algorithm"):
            self.sched_alg = parser.get("SCHEDULER", "algorithm")
        else:
            self.sched_alg = "FirstFit"
        if parser.has_option("SCHEDULER", "expire_after"):
            self.expire_after = parser.getint("SCHEDULER", "expire_after")

        if parser.has_option("SCHEDULER", "job_retries"):
            self.job_retries = parser.getint("SCHEDULER", "job_retries")

        if parser.has_option("FEASIBILITY", "resource_seen_within_hours"):
            self.resource_seen_within_hours = parser.getint(
                "FEASIBILITY", "resource_seen_within_hours"
            )
        if parser.has_option("FEASIBILITY", "skip_validation"):
            self.skip_validation = parser.get(
                "FEASIBILITY", "skip_validation"
            ).split()
        if parser.has_option("FEASIBILITY", "enable_suggest"):
            self.enable_suggest = parser.getboolean(
                "FEASIBILITY", "enable_suggest"
            )
        if parser.has_option("FEASIBILITY", "suggest_threshold"):
            self.suggest_threshold = parser.get(
                "FEASIBILITY", "suggest_threshold"
            )
        if parser.has_option("FEASIBILITY", "job_cond_green"):
            self.job_cond_green = parser.get(
                "FEASIBILITY", "job_cond_green"
            ).split()
        if parser.has_option("FEASIBILITY", "job_cond_yellow"):
            self.job_cond_yellow = parser.get(
                "FEASIBILITY", "job_cond_yellow"
            ).split()
        if parser.has_option("FEASIBILITY", "job_cond_orange"):
            self.job_cond_orange = parser.get(
                "FEASIBILITY", "job_cond_orange"
            ).split()
        if parser.has_option("FEASIBILITY", "job_cond_red"):
            self.job_cond_red = parser.get(
                "FEASIBILITY", "job_cond_red"
            ).split()
        if parser.has_option("SCM", "hg_path"):
            self.hg_path = parser.get("SCM", "hg_path")
        else:
            self.hg_path = ""
        if parser.has_option("SCM", "hgweb_scripts"):
            self.hgweb_scripts = parser.get("SCM", "hgweb_scripts")
        elif parser.has_option("SCM", "hgweb_path"):
            # Legacy name (including actual cgi script no longer used)
            self.hgweb_scripts = os.path.dirname(
                parser.get("SCM", "hgweb_path")
            )
        else:
            self.hgweb_scripts = ""

        if parser.has_option("TRACKER", "trac_admin_path"):
            self.trac_admin_path = parser.get("TRACKER", "trac_admin_path")
        else:
            self.trac_admin_path = ""
        if parser.has_option("TRACKER", "trac_ini_path"):
            self.trac_ini_path = parser.get("TRACKER", "trac_ini_path")
        else:
            self.trac_ini_path = ""
        if parser.has_option("TRACKER", "trac_id_field"):
            self.trac_id_field = parser.get("TRACKER", "trac_id_field")
        else:
            self.trac_id_field = "email"
        if parser.has_option("RESOURCES", "default_mount_re"):
            self.res_default_mount_re = parser.get(
                "RESOURCES", "default_mount_re"
            )

        if parser.has_option("WORKFLOWS", "vgrid_tasks_home"):
            self.workflows_vgrid_tasks_home = parser.get(
                "WORKFLOWS", "vgrid_tasks_home"
            )
        if parser.has_option("WORKFLOWS", "vgrid_patterns_home"):
            self.workflows_vgrid_patterns_home = parser.get(
                "WORKFLOWS", "vgrid_patterns_home"
            )
        if parser.has_option("WORKFLOWS", "vgrid_recipes_home"):
            self.workflows_vgrid_recipes_home = parser.get(
                "WORKFLOWS", "vgrid_recipes_home"
            )
        if parser.has_option("WORKFLOWS", "vgrid_history_home"):
            self.workflows_vgrid_history_home = parser.get(
                "WORKFLOWS", "vgrid_history_home"
            )

        if parser.has_option("QUOTA", "backend"):
            self.quota_backend = parser.get("QUOTA", "backend")
        if parser.has_option("QUOTA", "update_interval"):
            self.quota_update_interval = parser.getint(
                "QUOTA", "update_interval"
            )
        if parser.has_option("QUOTA", "user_limit"):
            self.quota_user_limit = parser.getint("QUOTA", "user_limit")
        if parser.has_option("QUOTA", "vgrid_limit"):
            self.quota_vgrid_limit = parser.getint("QUOTA", "vgrid_limit")

        if parser.has_option("ACCOUNTING", "update_interval"):
            self.accounting_update_interval = parser.getint(
                "ACCOUNTING", "update_interval"
            )

        if parser.has_option("SITE", "images"):
            self.site_images = parser.get("SITE", "images")

        if parser.has_option("SITE", "assets"):
            self.site_assets = parser.get("SITE", "assets")

        if parser.has_option("SITE", "user_id_format"):
            self.site_user_id_format = parser.get("SITE", "user_id_format")
            if self.site_user_id_format not in valid_user_id_formats:
                logger.warning(
                    "invalid user_id_format %r - using default"
                    % self.site_user_id_format
                )
                self.site_user_id_format = DEFAULT_USER_ID_FORMAT

        if parser.has_option("SITE", "autolaunch_page"):
            self.site_autolaunch_page = parser.get("SITE", "autolaunch_page")

        if parser.has_option("SITE", "landing_page"):
            self.site_landing_page = parser.get("SITE", "landing_page")
        if parser.has_option("SITE", "skin"):
            self.site_skin = parser.get("SITE", "skin")

        # Used in skin urls (assets just has a symlink for now)
        self.site_skin_base = os.path.join(
            self.site_assets, "skin", self.site_skin
        )
        if parser.has_option("SITE", "user_redirect"):
            self.site_user_redirect = parser.get("SITE", "user_redirect")

        # Menu items
        if parser.has_option("SITE", "base_menu"):
            menus = ["default", "simple", "advanced"]
            req = parser.get("SITE", "base_menu").split()
            self.site_base_menu = [i for i in req if i in menus]
        if parser.has_option("SITE", "default_menu"):
            req = parser.get("SITE", "default_menu").split()
            menu_items = get_menu_items()
            self.site_default_menu = [i for i in req if i in menu_items]
        if parser.has_option("SITE", "simple_menu"):
            req = parser.get("SITE", "simple_menu").split()
            menu_items = get_menu_items()
            self.site_simple_menu = [i for i in req if i in menu_items]
        if parser.has_option("SITE", "advanced_menu"):
            req = parser.get("SITE", "advanced_menu").split()
            menu_items = get_menu_items()
            self.site_advanced_menu = [i for i in req if i in menu_items]
        if parser.has_option("SITE", "user_menu"):
            req = parser.get("SITE", "user_menu").split()
            menu_items = get_menu_items()
            self.site_user_menu = [i for i in req if i in menu_items]

        # Init helper for user default page select
        # NOTE: we keep it simple - do not include site_user_menu entries here
        for page in self.site_default_menu:
            # Additional pages we want to exclude as default page
            if (
                page
                not in ["seafile", "settings", "setup", "logout"]
                + self.default_page
            ):
                self.default_page.append(page)

        if parser.has_option("SITE", "collaboration_links"):
            valid = ["default", "simple", "advanced"]
            req = parser.get("SITE", "collaboration_links").split()
            self.site_collaboration_links = [i for i in req if i in valid]
        # NOTE: site_vgrid_links is preserved for backwards compliance
        #       use the default or advanced ones in the code now
        if parser.has_option("SITE", "vgrid_links"):
            self.site_vgrid_links = parser.get("SITE", "vgrid_links").split()
        if parser.has_option("SITE", "default_vgrid_links"):
            self.site_default_vgrid_links = parser.get(
                "SITE", "default_vgrid_links"
            ).split()
        else:
            self.site_default_vgrid_links = self.site_vgrid_links
        if parser.has_option("SITE", "advanced_vgrid_links"):
            self.site_advanced_vgrid_links = parser.get(
                "SITE", "advanced_vgrid_links"
            ).split()
        else:
            self.site_advanced_vgrid_links = self.site_vgrid_links
        if parser.has_option("SITE", "vgrid_creators"):
            req = parser.get("SITE", "vgrid_creators").split()
            self.site_vgrid_creators = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "vgrid_managers"):
            req = parser.get("SITE", "vgrid_managers").split()
            self.site_vgrid_managers = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "vgrid_label"):
            self.site_vgrid_label = parser.get("SITE", "vgrid_label").strip()
        if parser.has_option("SITE", "cloud_access"):
            req = parser.get("SITE", "cloud_access").split()
            self.site_cloud_access = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "signup_methods"):
            self.site_signup_methods = parser.get(
                "SITE", "signup_methods"
            ).split()
        if parser.has_option("SITE", "login_methods"):
            self.site_login_methods = parser.get(
                "SITE", "login_methods"
            ).split()
        else:
            self.site_login_methods = self.site_signup_methods
        if parser.has_option("SITE", "signup_hint"):
            self.site_signup_hint = parser.get("SITE", "signup_hint").strip()
        if parser.has_option("SITE", "signup_prefilter"):
            req = parser.get("SITE", "signup_prefilter").split()
            self.site_signup_prefilter = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "peers_prefilter"):
            req = parser.get("SITE", "peers_prefilter").split()
            self.site_peers_prefilter = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "peers_permit"):
            req = parser.get("SITE", "peers_permit").split()
            self.site_peers_permit = [i.split(":", 2) for i in req]
        if parser.has_option("SITE", "peers_notice"):
            self.site_peers_notice = parser.get("SITE", "peers_notice").strip()
        if parser.has_option("SITE", "csrf_protection"):
            csrf_protection = parser.get("SITE", "csrf_protection")
            if csrf_protection in (
                CSRF_MINIMAL,
                CSRF_WARN,
                CSRF_MEDIUM,
                CSRF_FULL,
            ):
                self.site_csrf_protection = csrf_protection
        else:
            self.site_csrf_protection = CSRF_WARN
        if parser.has_option("SITE", "password_policy"):
            password_policy = parser.get("SITE", "password_policy")
            if (
                password_policy
                in (POLICY_NONE, POLICY_WEAK, POLICY_MEDIUM, POLICY_HIGH)
                or password_policy.startswith(POLICY_MODERN)
                or password_policy.startswith(POLICY_CUSTOM)
            ):
                self.site_password_policy = password_policy
        else:
            self.site_password_policy = POLICY_NONE
        # Default to one global password_policy, but allow legacy log in policy
        # e.g. during a policy transition phase.
        if parser.has_option("SITE", "password_legacy_policy"):
            legacy_policy = parser.get("SITE", "password_legacy_policy")
            if (
                legacy_policy
                in (POLICY_NONE, POLICY_WEAK, POLICY_MEDIUM, POLICY_HIGH)
                or legacy_policy.startswith(POLICY_MODERN)
                or legacy_policy.startswith(POLICY_CUSTOM)
            ):
                self.site_password_legacy_policy = legacy_policy
        if parser.has_option("SITE", "password_cracklib"):
            self.site_password_cracklib = parser.getboolean(
                "SITE", "password_cracklib"
            )
        else:
            self.site_password_cracklib = False
        if parser.has_option("SITE", "extra_userpage_scripts"):
            self.site_extra_userpage_scripts = parser.get(
                "SITE", "extra_userpage_scripts"
            ).split()
        if parser.has_option("SITE", "extra_userpage_styles"):
            self.site_extra_userpage_styles = parser.get(
                "SITE", "extra_userpage_styles"
            ).split()
        if parser.has_option("SITE", "script_deps"):
            self.site_script_deps = parser.get("SITE", "script_deps").split()
        if parser.has_option("SITE", "external_doc"):
            self.site_external_doc = parser.get("SITE", "external_doc")
        if parser.has_option("SITE", "enable_wsgi"):
            self.site_enable_wsgi = parser.getboolean("SITE", "enable_wsgi")
        if parser.has_option("SITE", "enable_widgets"):
            self.site_enable_widgets = parser.getboolean(
                "SITE", "enable_widgets"
            )
        if parser.has_option("SITE", "enable_styling"):
            self.site_enable_styling = parser.getboolean(
                "SITE", "enable_styling"
            )
        if parser.has_option("SITE", "enable_griddk"):
            self.site_enable_griddk = parser.getboolean("SITE", "enable_griddk")
        if parser.has_option("SITE", "enable_freeze"):
            self.site_enable_freeze = parser.getboolean("SITE", "enable_freeze")
        if parser.has_option("SITE", "permanent_freeze"):
            # can be a space separated list of permanent flavors or a boolean
            # to make ALL flavors permanent or user-removable
            permanent_freeze = parser.get("SITE", "permanent_freeze").strip()
            if permanent_freeze.lower() in ("true", "1", "yes"):
                permanent_freeze = list(freeze_flavors)
            elif permanent_freeze.lower() in ("false", "0", "no"):
                permanent_freeze = []
            else:
                permanent_freeze = permanent_freeze.split(" ")
            self.site_permanent_freeze = permanent_freeze
        if parser.has_option("SITE", "freeze_admins"):
            admins = parser.get("SITE", "freeze_admins")
            self.site_freeze_admins = [
                admin.strip() for admin in admins.split(",")
            ]
        if parser.has_option("SITE", "freeze_to_tape"):
            self.site_freeze_to_tape = parser.get("SITE", "freeze_to_tape")
        if parser.has_option("SITE", "freeze_doi_url"):
            self.site_freeze_doi_url = parser.get("SITE", "freeze_doi_url")
        if parser.has_option("SITE", "freeze_doi_url_field"):
            self.site_freeze_doi_url_field = parser.get(
                "SITE", "freeze_doi_url_field"
            )
        if parser.has_option("SITE", "freeze_doi_text"):
            self.site_freeze_doi_text = parser.get("SITE", "freeze_doi_text")
        if parser.has_option("SITE", "enable_sharelinks"):
            self.site_enable_sharelinks = parser.getboolean(
                "SITE", "enable_sharelinks"
            )
        if parser.has_option("SITE", "sharelink_length"):
            self.site_sharelink_length = parser.getint(
                "SITE", "sharelink_length"
            )
        if parser.has_option("SITE", "enable_quota"):
            self.site_enable_quota = parser.getboolean("SITE", "enable_quota")
        if parser.has_option("SITE", "enable_accounting"):
            self.site_enable_accounting = parser.getboolean(
                "SITE", "enable_accounting"
            )
        if parser.has_option("SITE", "enable_transfers"):
            self.site_enable_transfers = parser.getboolean(
                "SITE", "enable_transfers"
            )
        if parser.has_option("GLOBAL", "user_transfers_log"):
            self.user_transfers_log = parser.get("GLOBAL", "user_transfers_log")
        if parser.has_option("GLOBAL", "user_notify_log"):
            self.user_notify_log = parser.get("GLOBAL", "user_notify_log")
        if parser.has_option("GLOBAL", "user_auth_log"):
            self.user_auth_log = parser.get("GLOBAL", "user_auth_log")
        syslog_gdp = None
        if parser.has_option("SITE", "enable_gdp"):
            self.site_enable_gdp = parser.getboolean("SITE", "enable_gdp")
            if not skip_log and self.site_enable_gdp:
                syslog_gdp = SYSLOG_GDP

        # Init GDP logger
        if self.gdp_logger_obj:
            self.gdp_logger_obj.reopen()
        else:
            self.gdp_logger_obj = Logger(
                self.loglevel, syslog=syslog_gdp, app="main-gdp"
            )
        assert self.gdp_logger_obj is not None
        self.gdp_logger = self.gdp_logger_obj.logger

        # GDP log scrambling support - algorithm name or alias
        if parser.has_option("GLOBAL", "gdp_id_scramble"):
            _id_scramble = parser.get("GLOBAL", "gdp_id_scramble").lower()
            if _id_scramble not in GDP_SCRAMBLERS:
                raise ValueError(
                    "Invalid gdp_id_scramble value: %s" % _id_scramble
                )
            self.gdp_id_scramble = _id_scramble

        if parser.has_option("GLOBAL", "gdp_path_scramble"):
            _path_scramble = parser.get("GLOBAL", "gdp_path_scramble").lower()
            if _path_scramble not in GDP_SCRAMBLERS:
                raise ValueError(
                    "Invalid gdp_path_scramble value: %s" % _path_scramble
                )
            self.gdp_path_scramble = _path_scramble

        if parser.has_option("GLOBAL", "gdp_email_notify"):
            self.gdp_email_notify = parser.getboolean(
                "GLOBAL", "gdp_email_notify"
            )

        if self.site_enable_gdp and parser.has_option(
            "GLOBAL", "gdp_data_categories"
        ):
            data_categories = None
            load_path = parser.get("GLOBAL", "gdp_data_categories")
            if os.path.isfile(load_path):
                data_categories = load_json(
                    load_path, logger, convert_utf8=False
                )
                if data_categories:
                    self.gdp_data_categories = data_categories
            if not data_categories:
                logger.error(
                    "gdp_data_categories: %r " % load_path
                    + "is not a valid data_categoriesfile!"
                )

        if parser.has_option("SITE", "enable_put"):
            self.site_enable_put = parser.getboolean("SITE", "enable_put")

        if parser.has_option("SITE", "transfers_from"):
            transfers_from_str = parser.get("SITE", "transfers_from")
            unique_transfers_from = []
            for i in transfers_from_str.split(" "):
                if i and i not in unique_transfers_from:
                    unique_transfers_from.append(i)
            self.site_transfers_from = unique_transfers_from
        if parser.has_option("SITE", "transfer_log"):
            self.site_transfer_log = parser.get("SITE", "transfer_log")
        # Fall back to server_fqdn if not set or no valid entries
        if not self.site_transfers_from:
            self.site_transfers_from = [self.server_fqdn]
        # NOTE: single Support snippet provides the V3 Support popup content
        if parser.has_option("SITE", "support_snippet_url"):
            self.site_support_snippet_url = parser.get(
                "SITE", "support_snippet_url"
            )
        # NOTE: single About snippet provides the V3 About popup content
        if parser.has_option("SITE", "about_snippet_url"):
            self.site_about_snippet_url = parser.get(
                "SITE", "about_snippet_url"
            )
        # NOTE: Tips page provides all the tip of the day content to pick from
        if parser.has_option("SITE", "tips_snippet_url"):
            self.site_tips_snippet_url = parser.get("SITE", "tips_snippet_url")
        if parser.has_option("SITE", "status_url"):
            self.site_status_url = parser.get("SITE", "status_url")

        if parser.has_option("SITE", "enable_sitestatus"):
            self.site_enable_sitestatus = parser.getboolean(
                "SITE", "enable_sitestatus"
            )
        if parser.has_option("SITE", "status_events"):
            self.site_status_events = parser.get("SITE", "status_events")
        if parser.has_option("SITE", "status_system_match"):
            self.site_status_system_match = parser.get(
                "SITE", "status_system_match"
            ).split()
        if parser.has_option("SITE", "security_scanners"):
            self.site_security_scanners = parser.get(
                "SITE", "security_scanners"
            ).split()
        # Fall back to a static 'random' salt string since we need it to
        # remain constant
        static_rand = b"w\xff\xcft\xaf/\x089 B\x1eG\x84i\x97a"
        self.site_digest_salt = base64.b16encode(static_rand)
        if parser.has_option("SITE", "digest_salt"):
            # Salt must be upper case hex
            salt = expand_external_sources(
                self.logger, parser.get("SITE", "digest_salt")
            ).upper()
            try:
                _ = base64.b16decode(salt)
                self.site_digest_salt = salt
            except:
                raise ValueError("Invalid digest_salt value: %s" % salt)
        # TODO: use pwcrypto scramble/unscramble functions with salt everywhere
        # Fall back to a static 'empty' salt string since that is the legacy
        # behaviour and we need it to remain constant
        self.site_password_salt = ""
        if parser.has_option("SITE", "password_salt"):
            # Salt must be upper case hex
            salt = expand_external_sources(
                self.logger, parser.get("SITE", "password_salt")
            ).upper()
            try:
                _ = base64.b16decode(salt)
                self.site_password_salt = salt
            except:
                raise ValueError("Invalid password_salt value: %s" % salt)
        # Fall back to a static 'random' salt string since we need it to
        # remain constant
        static_rand = b"a\xff\xcft\xaf/\x089 B\x1eG\x84i\x97a"
        self.site_crypto_salt = base64.b16encode(static_rand)
        if parser.has_option("SITE", "crypto_salt"):
            # Salt must be upper case hex
            salt = expand_external_sources(
                self.logger, parser.get("SITE", "crypto_salt")
            ).upper()
            try:
                _ = base64.b16decode(salt)
                self.site_crypto_salt = salt
            except:
                raise ValueError("Invalid crypto_salt value: %s" % salt)

        if parser.has_option("SITE", "gpg_passphrase"):
            self.site_gpg_passphrase = parser.get("SITE", "gpg_passphrase")

        if parser.has_option("SITE", "swrepo_url"):
            self.site_swrepo_url = parser.get("SITE", "swrepo_url")
        if parser.has_option("SITE", "default_css"):
            self.site_default_css = parser.get("SITE", "default_css")
        else:
            self.site_default_css = "%s/default.css" % self.site_images
        if parser.has_option("SITE", "static_css"):
            self.site_static_css = parser.get("SITE", "static_css")
        else:
            self.site_static_css = "%s/static-skin.css" % self.site_images
        if parser.has_option("SITE", "custom_css"):
            self.site_custom_css = parser.get("SITE", "custom_css")
        else:
            self.site_custom_css = "%s/site-custom.css" % self.site_images
        if parser.has_option("SITE", "user_css"):
            self.site_user_css = parser.get("SITE", "user_css")
        else:
            self.site_user_css = "%s/%s" % (
                self.site_user_redirect,
                default_css_filename,
            )
        if parser.has_option("SITE", "fav_icon"):
            self.site_fav_icon = parser.get("SITE", "fav_icon")
        else:
            self.site_fav_icon = "%s/MiG-favicon.ico" % self.site_images
        if parser.has_option("SITE", "logo_left"):
            self.site_logo_left = parser.get("SITE", "logo_left")
        elif parser.has_option("SITE", "logo_image"):
            self.site_logo_left = parser.get("SITE", "logo_image")
        else:
            self.site_logo_left = "%s/MiG-logo-small.png" % self.site_images
        if parser.has_option("SITE", "logo_center"):
            self.site_logo_center = parser.get("SITE", "logo_center")
        elif parser.has_option("SITE", "logo_text"):
            self.site_logo_center = parser.get("SITE", "logo_text")
        if parser.has_option("SITE", "logo_right"):
            self.site_logo_right = parser.get("SITE", "logo_right")
        if parser.has_option("SITE", "support_text"):
            self.site_support_text = parser.get("SITE", "support_text")
        else:
            self.site_support_text = (
                '<a href="%s">Support & Questions</a>' % self.migserver_http_url
            )
        if parser.has_option("SITE", "support_image"):
            self.site_support_image = parser.get("SITE", "support_image")
        else:
            self.site_support_image = "%s/icons/help.png" % self.site_images

        if parser.has_option("SITE", "privacy_text"):
            self.site_privacy_text = parser.get("SITE", "privacy_text")
        if parser.has_option("SITE", "privacy_image"):
            self.site_privacy_image = parser.get("SITE", "privacy_image")
        if parser.has_option("SITE", "credits_text"):
            self.site_credits_text = parser.get("SITE", "credits_text")
        if parser.has_option("SITE", "credits_image"):
            self.site_credits_image = parser.get("SITE", "credits_image")
        else:
            self.site_credits_image = "%s/copyright.png" % self.site_images

        if parser.has_option("SITE", "datasafety_link"):
            self.site_datasafety_link = parser.get("SITE", "datasafety_link")
        if parser.has_option("SITE", "datasafety_text"):
            self.site_datasafety_text = parser.get("SITE", "datasafety_text")

        if parser.has_option("SITE", "myfiles_py_location"):
            self.myfiles_py_location = parser.get(
                "GLOBAL", "myfiles_py_location"
            )
        else:
            web_bin = "cgi-bin"
            if self.site_enable_wsgi:
                web_bin = "wsgi-bin"
            rel_url = os.path.join(web_bin, "ls.py")
            mig_cert_url = self.migserver_https_mig_cert_url
            ext_cert_url = self.migserver_https_ext_cert_url
            mig_oid_url = self.migserver_https_mig_oid_url
            ext_oid_url = self.migserver_https_ext_oid_url
            mig_oidc_url = self.migserver_https_mig_oidc_url
            ext_oidc_url = self.migserver_https_ext_oidc_url
            if mig_cert_url:
                mig_cert_url = os.path.join(mig_cert_url, rel_url)
            if ext_cert_url:
                ext_cert_url = os.path.join(ext_cert_url, rel_url)
            if mig_oid_url:
                mig_oid_url = os.path.join(mig_oid_url, rel_url)
            if ext_oid_url:
                ext_oid_url = os.path.join(ext_oid_url, rel_url)
            if mig_oidc_url:
                mig_oidc_url = os.path.join(mig_oidc_url, rel_url)
            if ext_oidc_url:
                ext_oidc_url = os.path.join(ext_oidc_url, rel_url)
            locations = []
            for i in self.site_login_methods:
                if (
                    i == "migcert"
                    and mig_cert_url
                    and mig_cert_url not in locations
                ):
                    locations.append(mig_cert_url)
                elif (
                    i == "extcert"
                    and ext_cert_url
                    and ext_cert_url not in locations
                ):
                    locations.append(ext_cert_url)
                elif (
                    i == "migoid"
                    and mig_oid_url
                    and mig_oid_url not in locations
                ):
                    locations.append(mig_oid_url)
                elif (
                    i == "extoid"
                    and ext_oid_url
                    and ext_oid_url not in locations
                ):
                    locations.append(ext_oid_url)
                elif (
                    i == "migoidc"
                    and mig_oidc_url
                    and mig_oidc_url not in locations
                ):
                    locations.append(mig_oidc_url)
                elif (
                    i == "extoidc"
                    and ext_oidc_url
                    and ext_oidc_url not in locations
                ):
                    locations.append(ext_oidc_url)
            self.myfiles_py_location = " ".join(locations)

        # Force-disable all incompatible or unsafe features in GDP mode
        if self.site_enable_gdp:
            # NOTE: we do not want legacy PUT handler on GDP sites
            self.site_enable_put = False
            # NOTE: ftps COULD be enabled with GDP tweaks like for sftp/webdavs
            self.site_enable_ftps = False
            # NOTE: jupyter and cloud require GDP compatible hosts and tweaks
            self.site_enable_jupyter = False
            self.site_enable_cloud = False
            # NOTE: unlimited transfers or sharelinks are a huge leak risk
            #       deposit-only versions COULD be developed
            self.site_enable_transfers = False
            self.site_enable_sharelinks = False
            # NOTE: compute jobs will require vast modifications to support GDP
            self.site_enable_resources = False
            self.site_enable_jobs = False
            self.site_enable_sshmux = False
            # NOTE: every operation must be clearly logged with explicit actor
            #       so at least analyse thoroughly before GDP-enabling these.
            self.site_enable_crontab = False
            self.site_enable_events = False
            self.site_enable_workflows = False
            # NOTE: duplicati+seafile rely on local files which may be an issue
            #       so at least analyse thoroughly before GDP-enabling.
            self.site_enable_duplicati = False
            self.site_enable_seafile = False
            # NOTE: GDPR lifetime is likely in conflict with freeze promises
            #       but a restricted freeze version COULD be developed.
            self.site_enable_freeze = False
            # NOTE: disable other probably harmless but non-essential features
            self.site_enable_imnotify = False
            self.site_enable_griddk = False
            self.site_enable_styles = False
            self.site_enable_widgets = False
            self.site_enable_gravatars = False
            # NOTE: so far only the V2 interface is supported on GDP sites
            self.user_interface = ["V2"]

        # Filter disabled features from vgrid links
        exclude_features = []
        if not self.site_enable_jobs:
            exclude_features += ["monitor"]
        if not self.site_enable_events:
            exclude_features += ["workflows"]
        if not self.trac_admin_path:
            exclude_features += ["tracker"]
        if not self.hg_path:
            exclude_features += ["scm"]
        def_links = self.site_default_vgrid_links
        def_links = [i for i in def_links if i not in exclude_features]
        self.site_default_vgrid_links = def_links
        adv_links = self.site_advanced_vgrid_links
        adv_links = [i for i in adv_links if i not in exclude_features]
        self.site_advanced_vgrid_links = adv_links

        # set test modes if requested

        if parser.has_option("GLOBAL", "enable_server_dist"):
            try:
                self.enable_server_dist = parser.getboolean(
                    "GLOBAL", "enable_server_dist"
                )
            except:
                logger.error("enable_server_dist: expected True or False!")

        # Only parse server dist options if actually enabled

        if self.enable_server_dist:
            logger.info("enabling server distribution")

            if parser.has_option("GLOBAL", "peerfile"):
                peerfile = parser.get("GLOBAL", "peerfile")
                self.peers = self.parse_peers(peerfile)

            if parser.has_option("GLOBAL", "migrate_limit"):
                self.migrate_limit = parser.get("GLOBAL", "migrate_limit")

            if parser.has_option("GLOBAL", "expire_peer"):
                self.expire_peer = parser.getint("GLOBAL", "expire_peer")

            # configure certs and keys

            if parser.has_option("GLOBAL", "server_cert"):
                self.server_cert = parser.get("GLOBAL", "server_cert")
            if parser.has_option("GLOBAL", "server_key"):
                self.server_key = parser.get("GLOBAL", "server_key")
            if parser.has_option("GLOBAL", "passphrase_file"):
                self.passphrase_file = parser.get("GLOBAL", "passphrase_file")
            ca_path = ""
            if parser.has_option("GLOBAL", "ca_path"):
                ca_path = parser.get("GLOBAL", "ca_path")
                if os.path.isdir(ca_path):
                    self.ca_dir = ca_path
                elif os.path.isfile(ca_path):
                    self.ca_file = ca_path
                else:
                    logger.error("ca_path is neither a file or directory!")
        # Force absolute log paths

        for _log_var in (
            "user_sftp_log",
            "user_sftp_subsys_log",
            "user_davs_log",
            "user_ftps_log",
            "user_openid_log",
            "user_monitor_log",
            "user_sshmux_log",
            "user_events_log",
            "user_cron_log",
            "user_janitor_log",
            "user_transfers_log",
            "user_notify_log",
            "user_imnotify_log",
            "user_auth_log",
            "user_chkuserroot_log",
            "user_chksidroot_log",
            "user_quota_log",
            "user_accounting_log",
        ):
            _log_path = getattr(self, _log_var)
            if not os.path.isabs(_log_path):
                setattr(self, _log_var, os.path.join(self.log_dir, _log_path))

        # Init auth logger

        if disable_auth_log:
            self.user_auth_log = None

        if self.auth_logger_obj:
            self.auth_logger_obj.reopen()
        else:
            self.auth_logger_obj = Logger(
                self.loglevel, logfile=self.user_auth_log, app="main-auth"
            )
        self.auth_logger = self.auth_logger_obj.logger

        # cert and key for generating a default proxy for nordugrid/ARC
        # resources
        if parser.has_option("GLOBAL", "nordugrid_cert"):
            self.nordugrid_cert = parser.get("GLOBAL", "nordugrid_cert")
        if parser.has_option("GLOBAL", "nordugrid_key"):
            self.nordugrid_key = parser.get("GLOBAL", "nordugrid_key")
        if parser.has_option("GLOBAL", "nordugrid_proxy"):
            self.nordugrid_proxy = parser.get("GLOBAL", "nordugrid_proxy")

        # if usage record dir is configured, generate them:

        if parser.has_option("GLOBAL", "usage_record_dir"):
            self.usage_record_dir = parser.get("GLOBAL", "usage_record_dir")

        # Automatic creation of users with a valid certificate

        if parser.has_option("GLOBAL", "auto_add_cert_user"):
            self.auto_add_cert_user = parser.getboolean(
                "GLOBAL", "auto_add_cert_user"
            )
        if parser.has_option("GLOBAL", "auto_add_oid_user"):
            self.auto_add_oid_user = parser.getboolean(
                "GLOBAL", "auto_add_oid_user"
            )
        if parser.has_option("GLOBAL", "auto_add_oidc_user"):
            self.auto_add_oidc_user = parser.getboolean(
                "GLOBAL", "auto_add_oidc_user"
            )
        else:
            # Fall back to oid setup
            self.auto_add_oidc_user = self.auto_add_oid_user
        if parser.has_option("GLOBAL", "auto_add_resource"):
            self.auto_add_resource = parser.getboolean(
                "GLOBAL", "auto_add_resource"
            )
        # Limit direct sign up without operator interaction using ID field and
        # regex pairs.
        # For autocreate auto_add_X_user must be True and auto_add_user_permit
        # specification must match actual user on all given fields.
        if parser.has_option("GLOBAL", "auto_add_user_permit"):
            req = parser.get("GLOBAL", "auto_add_user_permit").split()
            self.auto_add_user_permit = [i.split(":", 2) for i in req]
        # Limit peer accepted sign up without operator interaction using ID
        # field and regex pairs.
        # For autocreate auto_add_X_user must be True and
        # auto_add_user_with_peer specification must match actual user on all
        # given fields. Plus an active peer acceptance to match must exist.
        if parser.has_option("GLOBAL", "auto_add_user_with_peer"):
            req = parser.get("GLOBAL", "auto_add_user_with_peer").split()
            self.auto_add_user_with_peer = [i.split(":", 2) for i in req]

        # Apply requested automatic filtering of selected auto add user fields
        if parser.has_option("GLOBAL", "auto_add_filter_method"):
            filter_method = parser.get("GLOBAL", "auto_add_filter_method")
            if filter_method not in valid_filter_methods:
                filter_method = ""
            self.auto_add_filter_method = filter_method
        if parser.has_option("GLOBAL", "auto_add_filter_fields"):
            filter_fields = parser.get("GLOBAL", "auto_add_filter_fields")
            valid_filter_fields = [i[0] for i in cert_field_order]
            self.auto_add_filter_fields = [
                i for i in filter_fields.split() if i in valid_filter_fields
            ]

        # Allow override of account valid days from shared.defaults
        if parser.has_option("GLOBAL", "cert_valid_days"):
            self.cert_valid_days = parser.getint("GLOBAL", "cert_valid_days")
        if parser.has_option("GLOBAL", "oid_valid_days"):
            # NOTE: openid 2.0 and connect share value for now
            self.oid_valid_days = parser.getint("GLOBAL", "oid_valid_days")
            self.oidc_valid_days = self.oid_valid_days
        # NOTE: custom_valid_days is legacy name
        if parser.has_option("GLOBAL", "generic_valid_days"):
            self.generic_valid_days = parser.getint(
                "GLOBAL", "generic_valid_days"
            )
        elif parser.has_option("GLOBAL", "custom_valid_days"):
            self.generic_valid_days = parser.getint(
                "GLOBAL", "custom_valid_days"
            )

        # Warn about missing IP check if in GDP mode
        if self.site_enable_gdp and not self.site_twofactor_strict_address:
            logger.warning(
                "twofactor_strict_address: "
                + "DISABLED and GDP ENABLED: "
                + "Hope this is a develop/test environment ?!?"
            )
        # Warn about missing 2FA requirement if in GDP mode
        if self.site_enable_gdp and not self.site_twofactor_mandatory_protos:
            logger.debug(
                "default %s twofactor_mandatory_protos in GDP mode."
                % keyword_all
            )
            self.site_twofactor_mandatory_protos = [keyword_all]

    def apply_loaded_config_to_division(self, division, config):
        defaults = _FIX_MISSING_DEFINITIONS[division]
        relevant = {
            k: config.get(division, k, fallback=defaults[k]) for k in defaults
        }
        normalise_division = getattr(
            self, "division_normalise_%s" % (division,)
        )
        normalise_division(relevant)

    def division_normalise_TEMPLATES(self, candidates):
        division = {}
        if (
            "base_packages" not in candidates
            or candidates["base_packages"] == keyword_auto
        ):
            base_packages = []
        else:
            base_packages = _split_non_empty_list(candidates["base_packages"])
        division["base_packages"] = base_packages

        if (
            "cache_dir" not in candidates
            or candidates["cache_dir"] == keyword_auto
        ):
            cache_dir = os.path.join(MIG_BASE, "state", "templates")
        else:
            cache_dir = os.path.abspath(candidates["cache_dir"])
        division["cache_dir"] = cache_dir

        self._divisions["TEMPLATES"] = SimpleNamespace(**division)
        return self._divisions["TEMPLATES"]

    def division(self, section_name, loaded_section=None):
        if section_name not in _FIX_MISSING_DEFINITIONS:
            raise NotImplementedError()

        try:
            return self._divisions[section_name]
        except KeyError:
            pass

        return self.division_normalise_TEMPLATES(
            _FIX_MISSING_DEFINITIONS["TEMPLATES"]
        )

    def parse_peers(self, peerfile):
        # read peer information from peerfile
        logger = self.logger
        assert logger is not None

        peers_dict = {}
        peer_conf = ConfigParser()

        try:
            peer_conf.read([peerfile])
            for section in peer_conf.sections():

                # set up defaults

                peer = {
                    "protocol": "https",
                    "fqdn": "no-such-mig-host.net",
                    "port": "443",
                    "migrate_cost": "1.0",
                    "rel_path": "status",
                }
                for key, val in peer_conf.items(section):
                    peer[key] = val

                    peers_dict[section] = peer
                    logger.debug("Added peer: %s", peer["fqdn"])
        except:

            logger.error("parsing peer conf file: %s", peerfile)

            # Show exception details

            logger.error("%s: %s", sys.exc_info()[0], sys.exc_info()[1])

        logger.info("Added %d peer(s) from %s", len(peers_dict), peerfile)
        return peers_dict

    @staticmethod
    def is_configuration_like(obj):
        """Does the given object quack like a MiG Configuration."""
        return inspect.ismethod(getattr(obj, "reload_config", None))

    @staticmethod
    def to_dict(obj):
        """Return a plain dictionary of the loaded configuration values only
        given a Configuration-like object as input."""
        assert Configuration.is_configuration_like(obj)
        return _configuraton_dict_without_noforward_keys(obj)


_CONFIGURATION_ARGUMENTS = (
    set(field.name for field in fields(Configuration))
    - _CONFIGURATION_NOFORWARD_KEYS
)


if "__main__" == __name__:
    conf = Configuration.load_config(
        os.path.expanduser("~/mig/server/MiGserver.conf"), verbose=True
    )
    print("conf.site_signup_methods: %s" % conf.site_signup_methods)
    print("conf.user_home: %s" % [conf.user_home])
