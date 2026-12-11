#
# --- BEGIN_HEADER ---
#
# __init__ - main logic for template support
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

"""
Template support library code.
"""

import os

from mig.lib.modulehelpers import import_module
from mig.lib.templates.store import (
    MissingCacheDirError,
    TemplateStore,
    UnknownTemplateError,
)


def init_global_templates(runtime_configuration):
    """
    Make a TemplateStore available within the active request context.
    """

    store = runtime_configuration.context_get("templates")
    if store:
        return store
    store = TemplateStore.from_configuration(runtime_configuration)
    runtime_configuration.context_set("templates", store)
    return store


def render_html_template(
    runtime_configuration, template_name, template_group, template_args
):
    """
    Render a template available within the active request context.
    """

    store = init_global_templates(runtime_configuration)
    template = store.grab_template(template_name, template_group, "html")
    bound = store.context.extend(template, template_args)
    return bound.render()


def get_packages_init_js_loaders(runtime_configuration):
    """
    Extract the template base_package javascript bootstrap script if provided
    """
    js_loaders = {}

    config_template_section = runtime_configuration.division(
        section_name="TEMPLATES"
    )
    base_packages = config_template_section.base_packages
    for package in base_packages:
        imported_package = import_module(package)
        if imported_package is None:
            continue

        package_loader_script = None
        if hasattr(imported_package, "INIT_JAVASCRIPT_LOADER") and isinstance(
            imported_package.INIT_JAVASCRIPT_LOADER, str
        ):
            js_loaders[package] = imported_package.INIT_JAVASCRIPT_LOADER

    return js_loaders


__all__ = [
    "MissingCacheDirError",
    "UnknownTemplateError",
    "get_packages_init_js_loaders",
    "init_global_templates",
    "render_html_template",
]
