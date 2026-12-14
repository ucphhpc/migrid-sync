#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# --- BEGIN_HEADER ---
#
# janitor - janitor helpers to handle recurring clean up and update tasks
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

"""Helpers for the janitor service which takes care of various recurring tasks
like clean up, cache updates and pruning of pending requests.
"""

import fnmatch
import os
import sys
import time

from mig.shared.accountreq import (
    accept_account_req,
    existing_user_collision,
    reject_account_req,
)
from mig.shared.base import get_user_id
from mig.shared.fileio import delete_file, listdir
from mig.shared.pwcrypto import verify_reset_token
from mig.shared.serial import load
from mig.shared.userdb import default_db_path, load_user_dict
from mig.shared.vgridaccess import get_resource_map, get_user_map, \
    get_vgrid_map, last_refresh, RESOURCES, USERS, VGRIDS

REMIND_REQ_DAYS = 5
EXPIRE_REQ_DAYS = 30
RETRY_NOTIFY_DAYS = 10
MANAGE_TRIVIAL_REQ_MINUTES = 5
# Throttle next attempt MANAGE_TRIVIAL_REQ_MINUTES times upon failed attempt.
# I.e. retry in MANAGE_TRIVIAL_REQ_MINUTES * THROTTLE_REQ_MULTIPLIER minutes.
THROTTLE_REQ_MULTIPLIER = 12
# Throttle next attempt MANAGE_EXPIRY_REQ_MINUTES times upon failed attempt.
MANAGE_EXPIRY_REQ_MINUTES = 120

EXPIRE_STATE_DAYS = 30
EXPIRE_DUMMY_JOBS_DAYS = 7
EXPIRE_TWOFACTOR_DAYS = 1

SECS_PER_MINUTE = 60
SECS_PER_HOUR = 60 * SECS_PER_MINUTE
SECS_PER_DAY = 24 * SECS_PER_HOUR

task_triggers = {}
manage_register = {}
expiry_register = {}


def __lookup_last_stamp(configuration, lookup_table, target):
    """Check if target is registered in lookup_table with a timestamp.
    Returns the timestamp of any such target in UN*X epoch time.
    """
    _logger = configuration.logger
    # Lazy init
    last_stamp = lookup_table[target] = lookup_table.get(target, -1)
    if last_stamp > 0:
        _logger.debug("last %s target registered at %d" % (target, last_stamp))
    else:
        _logger.debug("no last %s target registered in history" % target)
    return last_stamp


def __update_last_stamp(configuration, lookup_table, target, stamp):
    """Update target mark in lookup_table with stamp in UN*X epoch time.
    Returns the same updated timestamp for the mark.
    """
    _logger = configuration.logger
    # TODO: add a more persistent marker e.g. in mig system run or files to
    #      remember last status across restarts and reboots?
    _logger.debug("register %s target stamp at %d" % (target, stamp))
    lookup_table[target] = stamp
    return lookup_table[target]


def __remove_last_stamp(configuration, lookup_table, target):
    """Remove any saved target mark in lookup_table. Returns the saved
    timestamp for the removed mark or -1 if not found.
    """
    if target in lookup_table:
        saved = lookup_table[target]
        del lookup_table[target]
    else:
        saved = -1
    return saved


def _lookup_last_run(configuration, target):
    """Check if target task is pending using internal accounting for task.
    Returns the timestamp when the task was last run in UN*X epoch time.
    """
    return __lookup_last_stamp(configuration, task_triggers, target)


def _update_last_run(configuration, target, stamp):
    """Update target task pending mark using internal accounting and supplied
    task stamp in UN*X epoch time.
    Returns the same updated timestamp for the task.
    """
    return __update_last_stamp(configuration, task_triggers, target, stamp)


def _lookup_throttle(configuration, register, target):
    """Check if target mark is in register from a previous failed attempt.
    Returns the stamp of any such registered failed attempt in UN*X epoch time.
    """
    return __lookup_last_stamp(configuration, register, target)


def _update_throttle(configuration, register, target, stamp, success):
    """Update target mark in register with supplied stamp in UN*X epoch time
    based on success boolean. Upon success any mark is removed as req is then
    gone.
    Returns the same updated timestamp if updated and -1 if it was removed.
    """
    if success:
        __remove_last_stamp(configuration, register, target)
        return -1
    else:
        __update_last_stamp(configuration, register, target, stamp)
        return stamp


def _clean_stale_state_files(
    configuration,
    target_dir,
    filename_patterns,
    expire_days,
    now,
    include_dotfiles=False,
):
    """Inspect and clean up stale state files matching any of filename_pattern
    in target_dir if they are at least expire_days old. Where filename_pattern
    is a list of wildcard strings checked with fnmatch. Dot-files are excluded
    from matching unless include_dotfiles is set. Directories are just skipped.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    handled = 0
    _logger.debug(
        "clean files matching %r in %r if older than %dd"
        % (filename_patterns, target_dir, expire_days)
    )
    for filename in listdir(target_dir):
        tmp_path = os.path.join(target_dir, filename)
        if not include_dotfiles and filename.startswith("."):
            continue
        if os.path.isdir(tmp_path):
            continue
        tmp_age = -1
        for pattern in filename_patterns:
            if fnmatch.fnmatch(filename, pattern):
                _logger.debug("checking if state file %r is stale" % tmp_path)
                if os.path.exists(tmp_path):
                    tmp_age = now - os.path.getmtime(tmp_path)
                else:
                    # File may be a broken symlink or was removed concurrently
                    _logger.debug(
                        (
                            "state file %r missing or broken symlink,"
                            " treating as stale"
                        )
                        % tmp_path
                    )
                    tmp_age = sys.maxsize
            else:
                continue
            tmp_age_days = tmp_age / SECS_PER_DAY
            _logger.debug(
                "found state file %r of age %ds / %dd"
                % (tmp_path, tmp_age, tmp_age_days)
            )
            if tmp_age_days > expire_days:
                _logger.info(
                    "remove stale tmp file in %r : %dd"
                    % (tmp_path, tmp_age_days)
                )
                if not delete_file(
                    tmp_path,
                    _logger,
                    allow_broken_symlink=True,
                    allow_missing=True,
                ):
                    _logger.error("failed to remove stale file %r" % tmp_path)
                handled += 1
    _logger.debug("handled %d stale state file cleanups" % handled)
    return handled


def clean_mig_system_files(configuration, now=None):
    """Inspect and clean up stale state files in mig_system_run.
    Returns the number of actual actions taken for central throttle handling.
    """
    if now is None:
        now = time.time()
    return _clean_stale_state_files(
        configuration,
        configuration.mig_system_files,
        ["tmp*", "no_grid_jobs*"],
        EXPIRE_STATE_DAYS,
        now,
    )


def clean_sessid_to_mrls_link_home(configuration, now=None):
    """Inspect and clean up stale state files in sessid_to_mrsl_link_home.
    Returns the number of actual actions taken for central throttle handling.
    """
    if now is None:
        now = time.time()
    return _clean_stale_state_files(
        configuration,
        configuration.sessid_to_mrsl_link_home,
        ["*"],
        EXPIRE_STATE_DAYS,
        now,
    )


def clean_webserver_home(configuration, now=None):
    """Inspect and clean up stale state files in webserver_home.
    Returns the number of actual actions taken for central throttle handling.
    """
    if now is None:
        now = time.time()
    return _clean_stale_state_files(
        configuration,
        configuration.webserver_home,
        ["*"],
        EXPIRE_STATE_DAYS,
        now,
    )


def clean_no_job_helpers(configuration, now=None):
    """Inspect and clean up stale state empty job helpers inside user_home.
    Returns the number of actual actions taken for central throttle handling.
    """
    if now is None:
        now = time.time()
    dummy_job_path = os.path.join(
        configuration.user_home, "no_grid_jobs_in_grid_scheduler"
    )
    return _clean_stale_state_files(
        configuration, dummy_job_path, ["*"], EXPIRE_DUMMY_JOBS_DAYS, now
    )


def clean_twofactor_sessions(configuration, now=None):
    """Inspect and clean up stale state files in twofactor_home.
    Returns the number of actual actions taken for central throttle handling.
    """
    if now is None:
        now = time.time()
    return _clean_stale_state_files(
        configuration,
        configuration.twofactor_home,
        ["*"],
        EXPIRE_TWOFACTOR_DAYS,
        now,
    )


def handle_state_cleanup(configuration, now=None):
    """Inspect various state dirs to clean up general stale old temporay files.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    _logger.debug("handle pending state cleanups")
    handled += clean_mig_system_files(configuration, now)
    handled += clean_webserver_home(configuration, now)
    if configuration.site_enable_jobs:
        handled += clean_no_job_helpers(configuration, now)
    # TODO: handle gzip of events files like cronjob
    if handled > 0:
        _logger.info("handled %d pending state cleanup(s)" % handled)
    else:
        _logger.debug("no pending state cleanups")
    return handled


def handle_session_cleanup(configuration, now=None):
    """Inspect various state dirs to clean up stale session files specifically.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    _logger.debug("handle pending session cleanups")
    if configuration.site_enable_jobs:
        handled += clean_sessid_to_mrls_link_home(configuration, now)
    handled += clean_twofactor_sessions(configuration, now)
    # TODO: handle client session tracking cleanup (cleansessions.py)
    if handled > 0:
        _logger.info("handled %d pending session cleanup(s)" % handled)
    else:
        _logger.debug("no pending session cleanups")
    return handled


def manage_single_req(configuration, req_id, req_path, db_path, now):
    """Inspect single request in req_path and take care of it if it does not
    require operator interaction. That is, accept or reject password reset
    depending on reset token validity, renew account if the complete peer
    acceptance is in place and reject request if obviously invalid.
    """
    _logger = configuration.logger
    # Throttle early to avoid loading pickle etc.
    throttle_secs = 60 * MANAGE_TRIVIAL_REQ_MINUTES * THROTTLE_REQ_MULTIPLIER
    if (
        _lookup_throttle(configuration, manage_register, req_path)
        + throttle_secs
        > now
    ):
        _logger.debug("throttle down account request %s retry" % req_id)
        return

    req_dict = load(req_path)
    client_id = get_user_id(configuration, req_dict)
    # NOTE: use timestamp from saved request file if available
    req_timestamp = req_dict.get("accepted_terms", now)
    req_expire = req_dict.get("expire", now)
    user_dict = load_user_dict(_logger, client_id, db_path)
    req_invalid = req_dict.get("invalid", None)
    authorized = req_dict.get("authorized", False)
    reset_token = req_dict.get("reset_token", "")
    req_auth = req_dict.get("auth", ["migoid"])[-1]
    auth_type = req_auth.lstrip("mig").lstrip("ext")
    user_copy = True
    admin_copy = True
    default_renew = False
    if req_invalid:
        _logger.info("%r made an invalid account request" % client_id)
        # NOTE: 'invalid' is a list of validation error strings if set
        reason = "invalid request: %s." % ". ".join(req_invalid)
        rej_status, rej_err = reject_account_req(
            req_id,
            configuration,
            reason,
            user_copy=user_copy,
            admin_copy=admin_copy,
            auth_type=auth_type,
        )
        if not rej_status:
            _logger.warning(
                "failed to reject invalid %r account request: %s"
                % (client_id, rej_err)
            )
        else:
            _logger.info("rejected invalid %r account request" % client_id)
        _update_throttle(
            configuration, manage_register, req_path, now, rej_status
        )
    elif authorized:
        _logger.info(
            "%r requested renew and authorized password change" % client_id
        )
        peer_id = user_dict.get("peers", [None])[0]
        # NOTE: let authorized reqs (with valid peer) renew even with pw change
        default_renew = True
        acc_status, acc_err = accept_account_req(
            req_id,
            configuration,
            peer_id,
            user_copy=user_copy,
            admin_copy=admin_copy,
            auth_type=auth_type,
            default_renew=default_renew,
        )
        if not acc_status:
            _logger.warning(
                "failed authorized %r access renew: %s" % (client_id, acc_err)
            )
        else:
            _logger.info("accepted authorized %r access renew" % client_id)
        _update_throttle(
            configuration, manage_register, req_path, now, acc_status
        )
    elif reset_token:
        # TODO: handle loaded user_dict == None here (e.g. recently removed)
        #       to avoid verify_reset_token failing on DN access.
        valid_reset = verify_reset_token(
            configuration, user_dict, reset_token, req_auth, req_timestamp
        )
        if valid_reset:
            _logger.info(
                "%r requested and authorized password reset" % client_id
            )
            peer_id = user_dict.get("peers", [None])[0]
            acc_status, acc_err = accept_account_req(
                req_id,
                configuration,
                peer_id,
                user_copy=user_copy,
                admin_copy=admin_copy,
                auth_type=auth_type,
                default_renew=default_renew,
            )
            if not acc_status:
                _logger.warning(
                    "failed to accept %r password reset: %s"
                    % (client_id, acc_err)
                )
            else:
                _logger.info("accepted %r password reset" % client_id)
            _update_throttle(
                configuration, manage_register, req_path, now, acc_status
            )
        else:
            _logger.warning(
                "%r requested password reset with bad token: %s"
                % (client_id, reset_token)
            )
            reason = "invalid password reset token"
            rej_status, rej_err = reject_account_req(
                req_id,
                configuration,
                reason,
                user_copy=user_copy,
                admin_copy=admin_copy,
                auth_type=auth_type,
            )
            if not rej_status:
                _logger.warning(
                    "failed to reject %r password reset: %s"
                    % (client_id, rej_err)
                )
            else:
                _logger.info("rejected %r password reset" % client_id)
            _update_throttle(
                configuration, manage_register, req_path, now, rej_status
            )
    elif req_expire < now:
        #  NOTE: probably should no longer happen after initial auto clean
        _logger.warning("%r request is now past expire" % client_id)
        reason = "expired request - please re-request if still relevant"
        rej_status, rej_err = reject_account_req(
            req_id,
            configuration,
            reason,
            user_copy=user_copy,
            admin_copy=admin_copy,
            auth_type=auth_type,
        )
        if not rej_status:
            _logger.warning(
                "failed to reject expired %r request: %s" % (client_id, rej_err)
            )
        else:
            _logger.info("rejected %r request now past expire" % client_id)
        _update_throttle(
            configuration, manage_register, req_path, now, rej_status
        )
    elif existing_user_collision(configuration, req_dict, client_id):
        _logger.warning("ID collision in request from %r" % client_id)
        reason = "ID collision - please re-request with *existing* ID fields"
        rej_status, rej_err = reject_account_req(
            req_id,
            configuration,
            reason,
            user_copy=user_copy,
            admin_copy=admin_copy,
            auth_type=auth_type,
        )
        if not rej_status:
            _logger.warning(
                "failed to reject %r request with ID collision: %s"
                % (client_id, rej_err)
            )
        else:
            _logger.info("rejected %r request with ID collision" % client_id)
        _update_throttle(
            configuration, manage_register, req_path, now, rej_status
        )
    elif user_dict:

        _logger.debug(
            "%r requested access renewal but not automated" % client_id
        )
        # TODO: renew if trivial with existing valid peer?
        _update_throttle(configuration, manage_register, req_path, now, False)
    else:
        _logger.debug(
            "%r requested a new account requiring operator" % client_id
        )
        _update_throttle(configuration, manage_register, req_path, now, False)


def manage_trivial_user_requests(configuration, now=None):
    """Inspect user_pending dir and take care of any request, which do not
    require operator interaction. That is, accept or reject any password reset
    requests depending on reset token validity, renew any with complete peer
    acceptance and reject any obviously invalid requests.
    Relies on various checks taking place during account request to detect but
    silently mark e.g. invalid password change and invalid peers to avoid
    password guessing and information disclosure.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    now = time.time()
    db_path = default_db_path(configuration)
    # TODO: handle duplicate requests here, too?
    for filename in listdir(configuration.user_pending):
        if filename.startswith("."):
            continue
        req_id = filename
        req_path = os.path.join(configuration.user_pending, req_id)
        _logger.debug("checking if account request in %r is trivial" % req_path)
        req_age = now - os.path.getmtime(req_path)
        req_age_minutes = req_age / SECS_PER_MINUTE
        if req_age_minutes > MANAGE_TRIVIAL_REQ_MINUTES:
            _logger.info(
                "found pending account request in %r : %dm"
                % (req_path, req_age_minutes)
            )
            manage_single_req(configuration, req_id, req_path, db_path, now)
            handled += 1
    _logger.debug("handled %d trivial user account request action(s)" % handled)
    return handled


def remind_and_expire_user_pending(configuration, now=None):
    """Inspect user_pending dir and inform about pending but aging account
    requests that need operator or user action.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    now = time.time()
    for filename in listdir(configuration.user_pending):
        if filename.startswith("."):
            continue
        req_id = filename
        req_path = os.path.join(configuration.user_pending, req_id)
        _logger.debug("checking account request in %r" % req_path)
        # Throttle early to avoid loading pickle etc.
        throttle_secs = 60 * MANAGE_EXPIRY_REQ_MINUTES * THROTTLE_REQ_MULTIPLIER
        if (
            _lookup_throttle(configuration, expiry_register, req_path)
            + throttle_secs
            > now
        ):
            _logger.debug(
                "throttle down expiry of account request %s retry" % req_id
            )
            continue
        req_age = now - os.path.getmtime(req_path)
        req_age_days = req_age / SECS_PER_DAY
        req_dict = load(req_path)
        client_id = get_user_id(configuration, req_dict)
        req_auth = req_dict.get("auth", ["migoid"])[-1]
        auth_type = req_auth.lstrip("mig").lstrip("ext")
        if req_age_days > REMIND_REQ_DAYS:
            _logger.info(
                "found stale account request in %r : %dd"
                % (req_path, req_age_days)
            )
            # TODO: actually remind operator and user that request is pending
            #       ... possibly with copy to peers if pending acceptance.

            remind_status = False
            _update_throttle(
                configuration, expiry_register, req_path, now, remind_status
            )
            handled += 1
        if req_age_days > EXPIRE_REQ_DAYS:
            _logger.info(
                "found expired account request from %r in %s : %dd"
                % (client_id, req_path, req_age_days)
            )
            reason = (
                "failed to be verified and accepted within %d day limit"
                % EXPIRE_REQ_DAYS
            )
            # Retry with user notify for some days before silent clean on error
            if req_age_days > EXPIRE_REQ_DAYS + RETRY_NOTIFY_DAYS:
                user_copy = False
            else:
                user_copy = True
            admin_copy = True
            rej_status, rej_err = reject_account_req(
                req_id,
                configuration,
                reason,
                user_copy=user_copy,
                admin_copy=admin_copy,
                auth_type=auth_type,
            )
            if not rej_status:
                _logger.warning(
                    "failed to expire %s request from %r: %s"
                    % (req_id, client_id, rej_err)
                )
            else:
                _logger.info("expired %s request from %r" % (req_id, client_id))
            _update_throttle(
                configuration, expiry_register, req_path, now, rej_status
            )
            handled += 1
    _logger.debug("handled %d user account request action(s)" % handled)
    return handled


def handle_pending_requests(configuration, now=None):
    """Inspect various state dirs to remind or clean up stale requests.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    _logger.debug("handle pending requests")
    handled += manage_trivial_user_requests(configuration, now)
    handled += remind_and_expire_user_pending(configuration, now)
    # TODO: actually handle more requests like resources and peers
    if handled > 0:
        _logger.info("handled %d pending requests" % handled)
    else:
        _logger.debug("no pending requests")
    return handled


def handle_cache_updates(configuration, now=None):
    """Inspect internal cache update markers and handle any corresponding cache
    updates in one place to avoid thrashing.
    Returns the number of actual actions taken for central throttle handling.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    handled = 0
    _logger.debug("handle pending cache updates")
    # NOTE: we use get_X_map here to throttle down and only refresh when needed
    user_map = get_user_map(configuration, caching=False)
    if last_refresh[USERS] > now:
        handled += 1
    if configuration.site_enable_resources:
        resource_map = get_resource_map(configuration, caching=False)
        if last_refresh[RESOURCES] > now:
            handled += 1
    vgrid_map = get_vgrid_map(configuration, caching=False)
    if last_refresh[VGRIDS] > now:
        handled += 1
    if handled > 0:
        _logger.info("handled %d pending cache updates" % handled)
    else:
        _logger.debug("no pending state cleanups")
    return handled


def handle_janitor_tasks(configuration, now=None):
    """A wrapper to take care of all regular janitor tasks like clean up and
    cache updates.
    Returns the number of actual tasks completed to let the main thread know if
    it should throttle down or continue next run right away.
    """
    _logger = configuration.logger
    if now is None:
        now = time.time()
    tasks_completed = 0
    _logger.info("handle any pending janitor tasks")
    if _lookup_last_run(configuration, "state-cleanup") + SECS_PER_DAY < now:
        tasks_completed += handle_state_cleanup(configuration, now)
        _update_last_run(configuration, "state-cleanup", now)
    if _lookup_last_run(configuration, "session-cleanup") + SECS_PER_HOUR < now:
        tasks_completed += handle_session_cleanup(configuration, now)
        _update_last_run(configuration, "session-cleanup", now)
    if _lookup_last_run(configuration, "pending-reqs") + SECS_PER_MINUTE < now:
        tasks_completed += handle_pending_requests(configuration, now)
        _update_last_run(configuration, "pending-reqs", now)
    if _lookup_last_run(configuration, "cache-updates") + SECS_PER_MINUTE < now:
        tasks_completed += handle_cache_updates(configuration, now)
        _update_last_run(configuration, "cache-updates", now)
    if tasks_completed > 0:
        _logger.info("handled %d janitor task(s)" % tasks_completed)
    else:
        _logger.info("janitor found no pending tasks")
    return tasks_completed
