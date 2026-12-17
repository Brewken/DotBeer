#!/usr/bin/env python3
#=======================================================================================================================
# scripts/validate.py is part of dotBeer and is copyright the following authors 2026:
#   • Matt Young <mfsy@yahoo.com>
#
# This Source Code Form is subject to the terms of the Mozilla Public License (MPL), version 2.0.  If a copy of the MPL
# was not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.
#
# DotBeer is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied
# warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the Mozilla Public License for more details.
#=======================================================================================================================
"""
Validate dotBeer (.beer) files.

Each file is first parsed, which also checks the rules in "File format details" in README.md that JSON Schema cannot
(eg that there are no duplicate keys, and no NaN or Infinity).  It is then checked in two passes:

  1. Against the JSON Schema in the schema/ directory (JSON Schema 2020-12).

  2. Against the rules that JSON Schema cannot express (see the description of LocalId in DotBeer.beer.schema):
       • every local ID is unique within the file, across all object types
       • every referred-to local ID is defined in the same file
       • every reference points to an object of the right type (eg a recipe's style_id is the ID of a style, or a
         stock use's brew_log_id is the ID of a brew log in one of the recipes)
     plus a few other cross-field consistency checks:
       • an addition schedule's `step` exists in the relevant mash / boil / fermentation procedure
       • a range's minimum is not greater than its maximum (where both use the same unit)
       • a brew log's ferment_date is not before its brew_date
       • a stock purchase's date_received is not before its date_ordered, and no stock use is dated before the stock
         was received (or, if it hasn't been received, ordered)
       • a stock purchase's amounts (ordered, received and used) all measure the same kind of thing (eg all mass).
         (The schema enforces this too, but its error messages are less helpful.)
       • a stock purchase's uses don't add up to more than was received (or, if nothing was received, ordered)
     and some plausibility checks, which give warnings rather than errors (because the file is still valid, and may well
     be correct, but it is worth double-checking the values):
       • equipment's foundation_volume (plus mash tun loss) leaves room for the mash in the vessel where the mash happens
       • equipment's default_batch_size, plus kettle loss and an hour's boil-off, fits in the kettle
     and a warning if the file uses a field that was added (per its "x-since" annotation in the schema) in a later
     version of the schema than the file's "version".

When an error in a property that comes from an "allOf" (eg a bad `reason` in StockUseCommon) makes that part of the
schema fail, JSON Schema then also reports the part's other properties as "unevaluated".  These knock-on errors are
removed, so that only the real problem is reported.  (A property name that is not declared anywhere in the schema, eg a
typo, is still reported.)

Before any files are checked, the schema files themselves are checked: each must parse, every "$ref" in them must
resolve, and every "x-refers-to" and "x-since" annotation must be valid.  (Otherwise a broken $ref is only reported if and when a file happens to exercise it.)

Files that are deliberately invalid (eg in examples/invalid/) must start with one or more comment lines of the form

    // EXPECT-INVALID: <text>

Such a file passes only if validation fails AND each <text> appears in at least one of the error messages.  This makes
sure a test file fails for the reason it is meant to, rather than some unrelated one.

Similarly, files that deliberately trigger warnings (eg in examples/warnings/) can have comment lines of the form

    // EXPECT-WARNING: <text>

and pass only if each <text> appears in at least one of the warnings.  (A file can have both EXPECT-INVALID and
EXPECT-WARNING lines.)

Usage:
    scripts/validate.py                     # Validate everything under examples/
    scripts/validate.py foo.beer bar/       # Validate the given files and (recursively) directories

Files under examples/ must also have a "version" matching the version of the schema (ie the version in the schema files'
$ids), so that the examples get updated whenever the schema version changes.  For other files, a different version is
only a warning, since it is perfectly normal for a file to have been written with an older version of the schema.  The
exception is an example that is deliberately at an older version (eg to test the upgrade rules below), which must say
so with a comment line of the form

    // EXPECT-VERSION: <version>

Occasionally, a new version of the schema tightens a rule in a way that would make some files written for an earlier
version invalid (eg amount_received in a stock purchase was optional before 1.3.0, and is now required).  A reader can
still handle such files, because there is an obvious way to upgrade them (eg, for amount_received, see the field's
description in StockPurchase.beer.schema).  So, for a file at an earlier version than the one that made the change, we
upgrade the file in the same way (in memory) before validating it, and give a warning for each change we make.  See
UPGRADES below.

Exit status: 0 if all files give the expected result; 1 if any do not; 2 if the schema itself is broken.

Dependencies:
 - jsonschema (https://python-jsonschema.readthedocs.io/), version 4.18 or later, which brings in `referencing`
"""

from __future__ import annotations

import argparse
import ast
import datetime
import os
import re
import sys
import urllib.parse
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterator

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from jsonc_parser.parser import JsoncParser  # noqa: E402  (Same JSONC handling as generateDocs.py)

try:
    import jsonschema
    import referencing
    import referencing.exceptions
    from referencing.jsonschema import DRAFT202012
except ImportError:
    sys.exit("This script needs jsonschema 4.18 or later -- eg `pip install jsonschema`")

REPO_ROOT = Path(__file__).resolve().parent.parent
EXAMPLES_DIR = REPO_ROOT / "examples"

#
# Fields ending in "_id" that are NOT local-ID cross-references
#
NON_REFERENCE_ID_FIELDS = {"local_id", "product_id"}

#
# For AdditionSchedule.stage, which recipe field gives the procedure, and which field of that procedure holds the steps
#
STAGE_PROCEDURES = {
    "add_to_mash"        : ("mash_id"        , "mash_steps"        ),
    "add_to_boil"        : ("boil_id"        , "boil_steps"        ),
    "add_to_fermentation": ("fermentation_id", "fermentation_steps"),
}

VERSION_RE = re.compile(r"^[0-9]+[.][0-9]+[.][0-9]+$")  # Same as VersionNumber in DotBeer.beer.schema

#
# For the stock checks, we need to know which units measure the same kind of thing (so we can spot, eg, a purchase
# received by mass but used by volume) and how to convert between them (so we can add up uses in different units).
# For each measure in Measurement.beer.schema, this gives the size of each unit in terms of a canonical one.  At start-up
# we check that the units here match the enums in the schema, so this can't silently get out of step with it.
#
# A few units have more than one definition in common use.  The ones used here are those defined in the descriptions of
# Mass and Volume in Measurement.beer.schema: in particular, bbl = US beer barrel = 31 US gallons; ibbl = imperial beer
# barrel = 36 imperial gallons; 1 icup = 10 ifloz; 1 itsp = 1 imperial fluid drachm = 1/8 ifloz; and 1 itbsp = 4 itsp =
# 1/2 ifloz.  If you change any of these, change the schema descriptions too (and vice versa).  (The exact factors only
# matter here when uses in different units add up to almost exactly the amount purchased.)
#
UNIT_CONVERSIONS: dict[str, dict[str, float]] = {
    "Mass": {  # In grams
        "mg" : 0.001,
        "g"  : 1.0,
        "kg" : 1000.0,
        "lb" : 453.59237,
        "oz" : 28.349523125,
    },
    "Volume": {  # In milliliters
        "ml"   : 1.0,
        "l"    : 1000.0,
        "tsp"  : 4.92892159375,
        "tbsp" : 14.78676478125,
        "floz" : 29.5735295625,
        "cup"  : 236.5882365,
        "pt"   : 473.176473,
        "qt"   : 946.352946,
        "gal"  : 3785.411784,
        "bbl"  : 117347.765304,  # US beer barrel = 31 US gallons
        "itsp" : 3.5516328125,
        "itbsp": 14.20653125,
        "ifloz": 28.4130625,
        "icup" : 284.130625,
        "ipt"  : 568.26125,
        "iqt"  : 1136.5225,
        "igal" : 4546.09,
        "ibbl" : 163659.24,  # Imperial beer barrel = 36 imperial gallons
    },
    "Count": {
        "count": 1.0,
    },
}
UNIT_TO_MEASURE = {unit: measure for measure, units in UNIT_CONVERSIONS.items() for unit in units}

#
# Allow for floating-point rounding when adding up amounts in different units
#
STOCK_TOLERANCE = 1e-9

#
# Matches each quoted property name in a jsonschema "Unevaluated properties are not allowed (...)" message
#
QUOTED_NAME_RE = re.compile(r"""'((?:[^'\\]|\\.)*)'|"((?:[^"\\]|\\.)*)\"""")

EXPECT_INVALID_RE = re.compile(r"^\s*//\s*EXPECT-INVALID:\s*(.+?)\s*$")
EXPECT_WARNING_RE = re.compile(r"^\s*//\s*EXPECT-WARNING:\s*(.+?)\s*$")
EXPECT_VERSION_RE = re.compile(r"^\s*//\s*EXPECT-VERSION:\s*(.+?)\s*$")


@dataclass
class Result:
    errors  : list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    # Set if the file's "version" differs from the schema version.  Kept separate from `errors` because it is handled
    # differently depending on whether the file is one of our examples (see main()).
    version_mismatch: str | None = None
    # The file's "version", if it has one (and it's a string)
    file_version: str | None = None


#=======================================================================================================================
# Schema loading
#=======================================================================================================================
def load_schemas(schema_dir: Path) -> tuple[dict[str, Any], referencing.Registry, str]:
    """
    Returns the root schema, a registry containing all the schemas (keyed by their $id), and the schema version (taken
    from the $ids, which all have the form https://dotbeer.org/schema/<version>/<file name>)
    """
    files = sorted(schema_dir.glob("*.beer.schema"))
    if not files:
        sys.exit(f"No *.beer.schema files found in {schema_dir}")

    registry: referencing.Registry = referencing.Registry()
    root = None
    id_to_file: dict[str, Path] = {}
    version_to_files: dict[str, list[str]] = {}
    for file in files:
        try:
            contents = JsoncParser.parse_file(str(file))
        except Exception as e:
            print(f"SCHEMA ERROR: cannot parse {file}: {e}")
            sys.exit(2)
        if not isinstance(contents, dict) or "$id" not in contents:
            print(f"SCHEMA ERROR: {file} has no $id")
            sys.exit(2)
        #
        # If two files declare the same $id, the later one silently replaces the earlier one in the registry, and every
        # $ref into the earlier one then fails.  (Easy to do when copying an existing schema file to start a new one.)
        #
        if contents["$id"] in id_to_file:
            print(f"SCHEMA ERROR: {file.name} and {id_to_file[contents['$id']].name} both have "
                  f"$id \"{contents['$id']}\"")
            sys.exit(2)
        id_to_file[contents["$id"]] = file
        #
        # The $id should end with the file name, otherwise relative $refs such as "Hop.beer.schema#/..." will not find
        # the file.
        #
        if contents["$id"].rsplit("/", 1)[-1] != file.name:
            print(f"SCHEMA ERROR: {file.name} has $id \"{contents['$id']}\", which does not end with the file name")
            sys.exit(2)
        #
        # The "directory" above the file name is the schema version, and it needs to be the same for all the files.
        # (Easy to get wrong when bumping the version, as it has to be changed in every file.)
        #
        id_parts = urllib.parse.urlparse(contents["$id"]).path.rstrip("/").split("/")
        version = id_parts[-2] if len(id_parts) >= 2 else ""
        if not VERSION_RE.match(version):
            print(f"SCHEMA ERROR: {file.name} has $id \"{contents['$id']}\", which does not contain a version number "
                  f"before the file name")
            sys.exit(2)
        version_to_files.setdefault(version, []).append(file.name)
        registry = registry.with_resource(contents["$id"],
                                          referencing.Resource.from_contents(contents,
                                                                             default_specification=DRAFT202012))
        if file.name == "DotBeer.beer.schema":
            root = contents

    if root is None:
        sys.exit(f"DotBeer.beer.schema not found in {schema_dir}")
    if len(version_to_files) > 1:
        print("SCHEMA ERROR: the schema files do not all have the same version in their $id:")
        for version, names in sorted(version_to_files.items()):
            print(f"    {version}: {', '.join(names)}")
        sys.exit(2)
    return root, registry.crawl(), next(iter(version_to_files))


def walk_refs(node: Any, pointer: str = "") -> Iterator[tuple[str, str]]:
    """Yields (JSON pointer, $ref value) for every $ref in a schema"""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "$ref" and isinstance(value, str):
                yield pointer, value
            else:
                yield from walk_refs(value, f"{pointer}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_refs(value, f"{pointer}/{index}")


def check_schema_refs(registry: referencing.Registry) -> list[str]:
    """Returns a list of problems with $refs that do not resolve"""
    schema_uris = sorted(uri for uri in registry
                         if isinstance(registry.contents(uri), dict) and registry.contents(uri).get("$id") == uri)
    problems = []
    missing_documents: dict[str, list[str]] = {}
    for uri in schema_uris:
        contents = registry.contents(uri)
        resolver = registry.resolver(base_uri=uri)
        file_name = uri.rsplit("/", 1)[-1]
        for pointer, ref in walk_refs(contents):
            where = f"{file_name}{pointer or '/'}"
            try:
                resolver.lookup(ref)
            except referencing.exceptions.Unresolvable:
                #
                # Distinguish "the referred-to schema file isn't loaded at all" (where we report once, rather than once
                # per $ref) from "the file is loaded but has no such definition".
                #
                target = urllib.parse.urljoin(uri, ref).split("#", 1)[0]
                if target not in schema_uris:
                    missing_documents.setdefault(target, []).append(where)
                else:
                    problems.append(f"{where}: $ref \"{ref}\" does not resolve")
    for target, wheres in sorted(missing_documents.items()):
        problems.insert(0, f"no schema file has $id \"{target}\", but {len(wheres)} $ref(s) refer to it "
                           f"(eg {wheres[0]}).  Loaded $ids are:\n" +
                           "\n".join(f"        {u}" for u in schema_uris))
    return problems


def walk_refers_to(node: Any, pointer: str = "") -> Iterator[tuple[str, str, Any]]:
    """
    Yields (JSON pointer, property name, "x-refers-to" value) for every property schema that has an "x-refers-to"
    annotation.  (This is our own keyword: it says that the property holds a local ID, and gives, as a JSON Pointer into
    the dotBeer file, the array in which the referred-to object must be.  Eg "x-refers-to": "/DotBeer/hops".)

    A "*" token matches any index of an array, for objects that are nested inside other objects.  Eg
    "x-refers-to": "/DotBeer/recipes/*/brew_logs" means the referred-to object must be a brew log of some recipe.
    """
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{pointer}/{key}"
            if pointer.endswith("/properties") and isinstance(value, dict) and "x-refers-to" in value:
                yield child, key, value["x-refers-to"]
            yield from walk_refers_to(value, child)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_refers_to(value, f"{pointer}/{index}")


def split_json_pointer(pointer: str) -> list[str]:
    """Splits a JSON Pointer (RFC 6901) into its (unescaped) reference tokens"""
    return [token.replace("~1", "/").replace("~0", "~") for token in pointer.split("/")[1:]]


def deref(node: Any, resolver: referencing.Resolver) -> tuple[Any, referencing.Resolver]:
    """
    Follows "$ref"s until we get to a schema that is not just a reference.  Returns that schema and the resolver to use
    for any relative "$ref"s inside it (which may be in a different schema file from the one we started in).
    """
    seen = set()
    while isinstance(node, dict) and isinstance(node.get("$ref"), str):
        if id(node) in seen:
            break  # Circular $ref -- shouldn't happen in our schema, but don't loop forever if it does
        seen.add(id(node))
        resolved = resolver.lookup(node["$ref"])
        node, resolver = resolved.contents, resolved.resolver
    return node, resolver


def schema_for_pointer(registry: referencing.Registry, root_schema: dict[str, Any], pointer: str) -> Any:
    """
    Returns the schema that applies, in a dotBeer file, at the place given by a JSON Pointer such as "/DotBeer/hops" or
    "/DotBeer/recipes/*/brew_logs", or None if there is no such place.  A "*" token means "any item of this array".

    We follow "$ref"s (so that we can get from the root schema into, eg, Recipe.beer.schema), "properties" and "items".
    We don't look inside "allOf" etc, as that is not needed for any of the places local IDs are currently defined.
    """
    node: Any = root_schema
    resolver = registry.resolver(base_uri=root_schema["$id"])
    for token in split_json_pointer(pointer):
        node, resolver = deref(node, resolver)
        if not isinstance(node, dict):
            return None
        if token == "*":
            if node.get("type") != "array":
                return None
            node = node.get("items")
        else:
            node = node.get("properties", {}).get(token)
        if node is None:
            return None
    node, _ = deref(node, resolver)
    return node


def pointer_matches(pattern: str, pointer: str) -> bool:
    """
    True if a JSON Pointer to an array in a dotBeer file (eg "/DotBeer/recipes/2/brew_logs") matches an "x-refers-to"
    target (eg "/DotBeer/recipes/*/brew_logs"), where "*" matches any array index.
    """
    pattern_tokens, pointer_tokens = split_json_pointer(pattern), split_json_pointer(pointer)
    return len(pattern_tokens) == len(pointer_tokens) and all(
        p == a or (p == "*" and a.isdigit()) for p, a in zip(pattern_tokens, pointer_tokens)
    )


def load_reference_fields(registry: referencing.Registry,
                          root_schema: dict[str, Any]) -> tuple[dict[str, str], list[str]]:
    """
    Returns a map from the name of each property that holds a local-ID cross-reference to the JSON Pointer of the array
    (in a dotBeer file) where the referred-to object must be, plus a list of any problems with the "x-refers-to"
    annotations.

    NB: We key on property name alone, so the same property name must refer to the same place wherever it is used.
    """
    schema_uris = sorted(uri for uri in registry
                         if isinstance(registry.contents(uri), dict) and registry.contents(uri).get("$id") == uri)
    fields: dict[str, tuple[str, str]] = {}  # property name -> (target, where defined)
    problems = []
    for uri in schema_uris:
        file_name = uri.rsplit("/", 1)[-1]
        for pointer, name, target in walk_refers_to(registry.contents(uri)):
            where = f"{file_name}{pointer}"
            if not isinstance(target, str) or not target.startswith("/"):
                problems.append(f"{where}: x-refers-to must be a JSON Pointer string, eg \"/DotBeer/hops\"")
                continue
            #
            # Check the target exists in the schema, by following it down from the root schema.  (This needs to
            # follow $refs because targets such as "/DotBeer/recipes/*/brew_logs" are inside other schema files.)
            #
            try:
                node = schema_for_pointer(registry, root_schema, target)
            except referencing.exceptions.Unresolvable:
                node = None  # check_schema_refs() will normally have caught this already
            if not isinstance(node, dict) or node.get("type") != "array":
                problems.append(f"{where}: x-refers-to \"{target}\" is not an array in the schema")
                continue
            if name in fields and fields[name][0] != target:
                problems.append(f"{where}: x-refers-to \"{target}\" conflicts with \"{fields[name][0]}\" for the "
                                f"same property name at {fields[name][1]}")
                continue
            fields.setdefault(name, (target, where))
    return {name: target for name, (target, _) in fields.items()}, problems


def walk_properties(node: Any, pointer: str = "") -> Iterator[tuple[str, str, Any]]:
    """Yields (JSON pointer, property name, property schema) for every property declared anywhere in a schema"""
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{pointer}/{key}"
            if pointer.endswith("/properties"):
                yield child, key, value
            yield from walk_properties(value, child)
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_properties(value, f"{pointer}/{index}")


def version_tuple(version: str) -> tuple[int, ...]:
    """Turns a version string such as "1.10.2" into something that compares correctly, eg (1, 10, 2)"""
    return tuple(int(part) for part in version.split("."))


@dataclass
class SinceFields:
    """
    Tells us, for a field in a dotBeer file, in which version of the schema it was added (per its "x-since" annotation).

    Most property names have the same x-since wherever they are declared (eg "locked" is declared in Mash, Boil and
    Fermentation, all with x-since 1.1.0), so we can key on property name alone.  However, some names have different
    x-since annotations in different places (eg "year" was in Hop from the start, but was only added to StockPurchaseHop
    in 1.3.0).  For those, we look up the schema that applies at the place in the file where the field is used.
    """
    by_name: dict[str, str]  # Property name -> x-since, for names with the same x-since everywhere they are declared
    mixed_names: set[str]    # Property names with different x-since annotations in different places
    registry: referencing.Registry
    root_schema: dict[str, Any]

    def since_for(self, path: str, key: str) -> str | None:
        """
        Returns the x-since for field `key` of the object at `path` (a JSON Pointer in a dotBeer file, eg
        "/DotBeer/hop_stock_purchases/0"), or None if the field has been there since 1.0.0.
        """
        if key in self.by_name:
            return self.by_name[key]
        if key not in self.mixed_names:
            return None
        #
        # Turn the path into a pattern that schema_for_pointer understands (eg "/DotBeer/hop_stock_purchases/*").
        # NB: As noted on schema_for_pointer, this does not look inside "allOf" etc, so this only works where the
        # property is declared directly in the "properties" of the schema that applies at that place in the file.
        # (load_since_fields checks this is the case.)
        #
        pattern = "/" + "/".join("*" if token.isdigit() else token for token in split_json_pointer(path))
        node = schema_for_pointer(self.registry, self.root_schema, pattern)
        prop_schema = node.get("properties", {}).get(key) if isinstance(node, dict) else None
        return prop_schema.get("x-since") if isinstance(prop_schema, dict) else None


def load_since_fields(registry: referencing.Registry,
                      root_schema: dict[str, Any],
                      schema_version: str) -> tuple[SinceFields, list[str]]:
    """
    Returns a SinceFields object for working out in which version of the schema each field was added, plus a list of any
    problems with the "x-since" annotations.

    "x-since" is our own keyword: it says in which version of the schema a property was added, eg "x-since": "1.1.0".
    (It is not needed for properties that have been there since 1.0.0.)

    See SinceFields for how we handle a property name that has different x-since annotations in different places.
    """
    schema_uris = sorted(uri for uri in registry
                         if isinstance(registry.contents(uri), dict) and registry.contents(uri).get("$id") == uri)
    declarations: dict[str, list[tuple[str | None, str]]] = {}  # property name -> [(x-since or None, where declared)]
    problems = []
    for uri in schema_uris:
        file_name = uri.rsplit("/", 1)[-1]
        for pointer, name, prop_schema in walk_properties(registry.contents(uri)):
            where = f"{file_name}{pointer}"
            since = prop_schema.get("x-since") if isinstance(prop_schema, dict) else None
            if since is not None:
                if not isinstance(since, str) or not VERSION_RE.match(since):
                    problems.append(f"{where}: x-since must be a version number string, eg \"1.1.0\"")
                    continue
                if version_tuple(since) > version_tuple(schema_version):
                    problems.append(f"{where}: x-since \"{since}\" is later than the schema version ({schema_version})")
                    continue
            declarations.setdefault(name, []).append((since, where))

    fields: dict[str, str] = {}
    mixed_names: set[str] = set()
    for name, decls in sorted(declarations.items()):
        values = {since for since, _ in decls}
        if values == {None}:
            continue
        if len(values) > 1:
            mixed_names.add(name)
            continue
        fields[name] = next(iter(values))

    #
    # For a name with different x-since annotations in different places, SinceFields.since_for has to find the
    # declaration that applies at each place in the file.  It can only do this for a declaration that is reachable from
    # a top-level array of the root schema (following "$ref", "properties" and "items", but not "allOf" etc).  So we
    # check here that every such declaration with an x-since is reachable that way.
    #
    reachable: set[tuple[int, str]] = set()  # (id of schema node, property name)
    def collect_reachable(node: Any, resolver: Any, depth: int = 0) -> None:
        node, resolver = deref(node, resolver)
        if not isinstance(node, dict) or depth > 20:
            return
        for name, prop_schema in node.get("properties", {}).items():
            if name in mixed_names:
                reachable.add((id(prop_schema), name))
            collect_reachable(prop_schema, resolver, depth + 1)
        if node.get("type") == "array" and "items" in node:
            collect_reachable(node["items"], resolver, depth + 1)
    collect_reachable(root_schema, registry.resolver(base_uri=root_schema["$id"]))
    for uri in schema_uris:
        file_name = uri.rsplit("/", 1)[-1]
        for pointer, name, prop_schema in walk_properties(registry.contents(uri)):
            if name in mixed_names and isinstance(prop_schema, dict) and prop_schema.get("x-since") is not None and \
               (id(prop_schema), name) not in reachable:
                problems.append(f"{file_name}{pointer}: property \"{name}\" has different x-since annotations in "
                                f"different places, so this declaration needs to be reachable from the root schema "
                                f"without going through allOf etc (which validate.py does not support)")
    return SinceFields(fields, mixed_names, registry, root_schema), problems


def walk_formats(node: Any, pointer: str = "") -> Iterator[tuple[str, str]]:
    """Yields (JSON pointer, format value) for every "format" keyword in a schema"""
    if isinstance(node, dict):
        for key, value in node.items():
            #
            # Inside "properties", keys are property names rather than keywords, so a property called "format" is not a
            # format keyword
            #
            if key == "format" and isinstance(value, str) and not pointer.endswith("/properties"):
                yield pointer, value
            else:
                yield from walk_formats(value, f"{pointer}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk_formats(value, f"{pointer}/{index}")


def check_format_support(registry: referencing.Registry, format_checker: jsonschema.FormatChecker) -> list[str]:
    """
    Returns a warning for each "format" used in the schema that the format checker cannot actually check.

    Several of jsonschema's format checkers depend on optional packages (eg "date-time" needs rfc3339-validator).  If
    the package is not installed, the format is silently treated as valid, so, eg, "2026-02-30T08:00:00Z" would be
    accepted.  (The "pattern" on such fields still catches most, but not all, mistakes.)
    """
    schema_uris = sorted(uri for uri in registry
                         if isinstance(registry.contents(uri), dict) and registry.contents(uri).get("$id") == uri)
    used: dict[str, str] = {}
    for uri in schema_uris:
        file_name = uri.rsplit("/", 1)[-1]
        for pointer, format_name in walk_formats(registry.contents(uri)):
            used.setdefault(format_name, f"{file_name}{pointer or '/'}")
    return [f"format \"{format_name}\" (used at eg {where}) is not being checked -- for full checking, "
            f"install jsonschema with the format extras, eg `pip install \"jsonschema[format-nongpl]\"`"
            for format_name, where in sorted(used.items()) if format_name not in format_checker.checkers]


def check_unit_tables(registry: referencing.Registry) -> list[str]:
    """
    Returns a list of problems where UNIT_CONVERSIONS (above) does not match the units in Measurement.beer.schema
    """
    measurement = next((registry.contents(uri) for uri in registry
                        if uri.endswith("/Measurement.beer.schema")), None)
    if not isinstance(measurement, dict):
        return ["cannot find Measurement.beer.schema"]
    problems = []
    for measure, conversions in UNIT_CONVERSIONS.items():
        try:
            schema_units = set(measurement["$defs"][measure]["properties"]["unit"]["enum"])
        except (KeyError, TypeError):
            problems.append(f"Measurement.beer.schema has no unit enum for {measure}")
            continue
        if schema_units != set(conversions):
            missing = sorted(schema_units - set(conversions))
            extra   = sorted(set(conversions) - schema_units)
            problems.append(f"units for {measure} in validate.py do not match Measurement.beer.schema "
                            f"(missing from validate.py: {missing or 'none'}; not in schema: {extra or 'none'})")
    return problems


def declared_property_names(registry: referencing.Registry) -> set[str]:
    """Returns the name of every property declared (in a "properties" keyword) anywhere in the schema"""
    names: set[str] = set()

    def visit(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    names.update(value.keys())
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    for uri in registry:
        visit(registry.contents(uri))
    return names


#=======================================================================================================================
# Pass 1: JSON Schema
#=======================================================================================================================
def describe_schema_error(error: jsonschema.ValidationError, message: str | None = None) -> str:
    #
    # An "anyOf" whose branches are all "required" means "must have at least one of these fields" (eg a Fermentable
    # needs at least one of its yield fields).  best_match (below) would just pick one branch and report, eg,
    # "'yield_fine_grind' is a required property", which wrongly suggests that particular field is mandatory.
    #
    if message is None and error.validator == "anyOf" and isinstance(error.validator_value, list) and all(
        isinstance(branch, dict) and set(branch) == {"required"} for branch in error.validator_value
    ):
        names = [name for branch in error.validator_value for name in branch["required"]]
        message = f"must have at least one of {', '.join(map(repr, names))}"
        path = "".join(f"/{p}" for p in error.absolute_path) or "(root)"
        return f"{path}: {message}"
    #
    # For oneOf/anyOf failures, the top-level message just dumps the whole instance, which is not very helpful.  Where
    # there is a more specific underlying error, report that instead.
    #
    if error.context:
        best = jsonschema.exceptions.best_match(error.context)
        if best is not None:
            error = best
    # Use JSON Pointer notation, for consistency with the messages from the other checks
    path = "".join(f"/{p}" for p in error.absolute_path) or "(root)"
    return f"{path}: {message if message is not None else error.message}"


def unevaluated_names(error: jsonschema.ValidationError) -> list[str]:
    """Returns the property names listed in an "Unevaluated properties are not allowed (...)" error"""
    names = []
    for match in QUOTED_NAME_RE.finditer(error.message):
        try:
            names.append(ast.literal_eval(match.group(0)))
        except (ValueError, SyntaxError):
            names.append(match.group(1) if match.group(1) is not None else match.group(2))
    return names


def schema_errors(document: Any, validator: jsonschema.protocols.Validator, declared_names: set[str]) -> list[str]:
    errors = sorted(validator.iter_errors(document), key=lambda e: list(map(str, e.absolute_path)))
    #
    # If part of an "allOf" fails (eg because StockUseCommon's `reason` has a bad value), JSON Schema treats all that
    # part's properties as not evaluated, so `"unevaluatedProperties": false` then reports them as unexpected, even
    # though they are perfectly valid.  We drop such knock-on errors, ie unevaluated properties that are declared
    # somewhere in the schema, in an object where (or inside which) there is another error.  We keep any property name
    # that is not declared anywhere (eg a typo), and we keep everything if there is no other error in the object (so
    # that, eg, a fermentable_id in a hop stock purchase is still reported).
    #
    other_error_paths = [tuple(e.absolute_path) for e in errors if e.validator != "unevaluatedProperties"]
    descriptions = []
    for error in errors:
        if error.validator == "unevaluatedProperties":
            path = tuple(error.absolute_path)
            if any(other[:len(path)] == path for other in other_error_paths):
                names = unevaluated_names(error)
                remaining = [name for name in names if name not in declared_names]
                if not remaining:
                    continue
                if len(remaining) < len(names):
                    descriptions.append(describe_schema_error(
                        error,
                        f"Unevaluated properties are not allowed ({', '.join(map(repr, remaining))} "
                        f"{'was' if len(remaining) == 1 else 'were'} unexpected)"
                    ))
                    continue
        descriptions.append(describe_schema_error(error))
    return descriptions


#=======================================================================================================================
# Pass 2: Things JSON Schema can't check
#=======================================================================================================================
def label(obj: Any, path: str) -> str:
    """Path plus, where available, the object's name -- to make messages easier to relate to the file"""
    if isinstance(obj, dict) and isinstance(obj.get("name"), str):
        return f"{path} (\"{obj['name']}\")"
    return path


def walk(node: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    """Yields (JSON pointer, node) for every object in the document"""
    yield path, node
    if isinstance(node, dict):
        for key, value in node.items():
            yield from walk(value, f"{path}/{key}")
    elif isinstance(node, list):
        for index, value in enumerate(node):
            yield from walk(value, f"{path}/{index}")


def check_local_ids(root: dict, result: Result) -> dict[str, tuple[str, str, Any]]:
    """
    Checks local IDs are unique across the whole file, and returns a map from local ID to (section, path, object)
    """
    defined: dict[str, tuple[str, str, Any]] = {}
    for section, items in root.items():
        if not isinstance(items, list):
            continue
        for path, obj in walk(items, f"/DotBeer/{section}"):
            if not isinstance(obj, dict) or not isinstance(obj.get("local_id"), str):
                continue
            local_id = obj["local_id"]
            if local_id in defined:
                _, first_path, first_obj = defined[local_id]
                result.errors.append(f"{label(obj, path)}: duplicate local ID \"{local_id}\" "
                                     f"(already used by {label(first_obj, first_path)})")
            else:
                defined[local_id] = (section, path, obj)
    return defined


def check_references(root: dict, defined: dict[str, tuple[str, str, Any]], reference_fields: dict[str, str],
                     declared_names: set[str], result: Result) -> None:
    for path, obj in walk(root, "/DotBeer"):
        if not isinstance(obj, dict):
            continue
        for key, value in obj.items():
            if key in reference_fields:
                expected = reference_fields[key]
                if not isinstance(value, str):
                    continue  # Schema validation will already have complained
                if value not in defined:
                    result.errors.append(f"{path}/{key}: local ID \"{value}\" is not defined anywhere in this file "
                                         f"(expected an item in {expected})")
                    continue
                _, target_path, target = defined[value]
                actual = target_path.rsplit("/", 1)[0]
                if not pointer_matches(expected, actual):
                    result.errors.append(f"{path}/{key}: local ID \"{value}\" refers to {label(target, target_path)}, "
                                         f"which is in {actual}, but {key} must refer to an item in {expected}")
            #
            # This warning is to catch a schema field that is missing its x-refers-to annotation, so it only applies
            # to names the schema declares.  An undeclared name (eg a misspelt field) is a problem with the file, not
            # the schema, and schema validation will already have reported it as an unevaluated property.
            #
            elif key.endswith("_id") and key not in NON_REFERENCE_ID_FIELDS and key in declared_names:
                result.warnings.append(f"{path}/{key}: field looks like a local ID reference, but its schema has no "
                                       f"x-refers-to annotation, so validate.py cannot check it")


def check_addition_steps(root: dict, defined: dict[str, tuple[str, str, Any]], result: Result) -> None:
    for recipe_index, recipe in enumerate(root.get("recipes", [])):
        if not isinstance(recipe, dict):
            continue
        recipe_path = f"/DotBeer/recipes/{recipe_index}"
        ingredients = recipe.get("ingredients", {})
        if not isinstance(ingredients, dict):
            continue
        for list_name, additions in ingredients.items():
            if not isinstance(additions, list):
                continue
            for index, addition in enumerate(additions):
                schedule = addition.get("schedule") if isinstance(addition, dict) else None
                if not isinstance(schedule, dict) or "step" not in schedule:
                    continue
                stage = schedule.get("stage")
                if stage not in STAGE_PROCEDURES:
                    continue  # Eg add_to_package -- no steps to check against
                where = f"{recipe_path}/ingredients/{list_name}/{index}/schedule/step"
                id_field, steps_field = STAGE_PROCEDURES[stage]
                procedure_id = recipe.get(id_field)
                if procedure_id is None:
                    result.errors.append(f"{where}: schedule is for step {schedule['step']} of {stage}, but recipe "
                                         f"\"{recipe.get('name')}\" has no {id_field}")
                    continue
                if procedure_id not in defined:
                    continue  # Already reported as a dangling reference
                procedure = defined[procedure_id][2]
                num_steps = len(procedure.get(steps_field, []))
                if isinstance(schedule["step"], int) and schedule["step"] > num_steps:
                    result.errors.append(f"{where}: schedule is for step {schedule['step']} of {stage}, but "
                                         f"\"{procedure.get('name')}\" only has {num_steps} step(s)")


def check_ranges(root: dict, result: Result) -> None:
    for path, obj in walk(root, "/DotBeer"):
        if not isinstance(obj, dict) or set(obj.keys()) != {"minimum", "maximum"}:
            continue
        low, high = obj["minimum"], obj["maximum"]
        if not (isinstance(low, dict) and isinstance(high, dict)):
            continue
        if low.get("unit") != high.get("unit"):
            continue  # Would need unit conversion -- not worth it here
        try:
            if low["value"] > high["value"]:
                result.errors.append(f"{path}: minimum ({low['value']} {low['unit']}) is greater than maximum "
                                     f"({high['value']} {high['unit']})")
        except (KeyError, TypeError):
            pass  # Schema validation will already have complained


def check_foundation_volume(root: dict, result: Result) -> None:
    """
    Checks that the room taken up by the foundation_volume (and, if there is a separate mash tun, the mash tun's loss)
    leaves some room for the mash itself in the vessel where the mash happens -- ie the mash tun or, if there is none,
    the kettle.  See the descriptions of Equipment and foundation_volume in Equipment.beer.schema.
    """
    for index, equipment in enumerate(root.get("equipments", [])):
        if not isinstance(equipment, dict) or "foundation_volume" not in equipment:
            continue
        has_mash_tun = isinstance(equipment.get("mash_tun"), dict)
        mash_vessel_name = "mash_tun" if has_mash_tun else "kettle"
        mash_vessel = equipment.get(mash_vessel_name)
        if not isinstance(mash_vessel, dict):
            continue  # Schema validation will already have complained (kettle is required)
        foundation = amount_in_canonical_units(equipment.get("foundation_volume"))
        capacity   = amount_in_canonical_units(mash_vessel.get("max_volume"))
        # The kettle's loss is about what's left after the boil, so only a mash tun's loss takes up room for the mash
        loss       = amount_in_canonical_units(mash_vessel.get("loss")) if has_mash_tun else ("Volume", 0.0)
        if not (foundation and loss and capacity):
            continue  # Schema validation will already have complained
        if foundation[1] + loss[1] >= capacity[1]:
            what = (f"foundation_volume ({describe_amount(equipment['foundation_volume'])}) plus mash_tun loss "
                    f"({describe_amount(mash_vessel['loss'])})") if has_mash_tun else \
                   f"foundation_volume ({describe_amount(equipment['foundation_volume'])})"
            result.warnings.append(
                f"{label(equipment, f'/DotBeer/equipments/{index}')}: {what} leaves no room for the mash in "
                f"{mash_vessel_name} max_volume ({describe_amount(mash_vessel['max_volume'])})"
            )


def check_default_batch_size(root: dict, result: Result) -> None:
    """
    Checks that the pre-boil volume needed for equipment's default_batch_size -- ie default_batch_size plus the kettle's
    loss plus an hour's boil-off (kettle boil_rate_per_hour) -- fits in the kettle (kettle max_volume).

    A program using the equipment for a new recipe is likely to work out a default pre-boil volume in this way (a 60
    minute boil being the most common), so, if it does not fit, the default batch size is almost certainly too big --
    eg because it is a manufacturer's nominal figure that assumes a shorter boil or a lower boil-off rate.  If
    boil_rate_per_hour is not given, we just check that default_batch_size plus kettle loss fits.
    """
    for index, equipment in enumerate(root.get("equipments", [])):
        if not isinstance(equipment, dict) or "default_batch_size" not in equipment:
            continue
        kettle = equipment.get("kettle")
        if not isinstance(kettle, dict):
            continue  # Schema validation will already have complained (kettle is required)
        batch_size = amount_in_canonical_units(equipment.get("default_batch_size"))
        loss       = amount_in_canonical_units(kettle.get("loss"))
        capacity   = amount_in_canonical_units(kettle.get("max_volume"))
        has_boil_off = "boil_rate_per_hour" in kettle
        boil_off   = amount_in_canonical_units(kettle.get("boil_rate_per_hour")) if has_boil_off else ("Volume", 0.0)
        if not (batch_size and loss and capacity and boil_off):
            continue  # Schema validation will already have complained
        pre_boil = batch_size[1] + loss[1] + boil_off[1]
        if pre_boil > capacity[1]:
            what = (f"default_batch_size ({describe_amount(equipment['default_batch_size'])}) plus kettle loss "
                    f"({describe_amount(kettle['loss'])})")
            if has_boil_off:
                what += f" plus 60 minutes' boil-off ({describe_amount(kettle['boil_rate_per_hour'])})"
            # Canonical unit for volume is milliliters
            result.warnings.append(
                f"{label(equipment, f'/DotBeer/equipments/{index}')}: {what} needs a pre-boil volume of "
                f"{pre_boil / 1000.0:g} l, which is more than kettle max_volume "
                f"({describe_amount(kettle['max_volume'])})"
            )


def check_brew_log_dates(root: dict, result: Result) -> None:
    for recipe_index, recipe in enumerate(root.get("recipes", [])):
        if not isinstance(recipe, dict):
            continue
        for log_index, log in enumerate(recipe.get("brew_logs", [])):
            if not isinstance(log, dict) or "brew_date" not in log or "ferment_date" not in log:
                continue
            try:
                brew_date    = datetime.date.fromisoformat(log["brew_date"])
                ferment_date = datetime.date.fromisoformat(log["ferment_date"])
            except (TypeError, ValueError):
                continue  # Schema validation will already have complained
            if ferment_date < brew_date:
                result.errors.append(f"/DotBeer/recipes/{recipe_index}/brew_logs/{log_index}: ferment_date "
                                     f"{ferment_date} is before brew_date {brew_date}")


def parse_date(value: Any) -> datetime.date | None:
    """Returns the date, or None if it is missing or invalid (in which case schema validation will have complained)"""
    try:
        return datetime.date.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        return None


def amount_in_canonical_units(amount: Any) -> tuple[str, float] | None:
    """
    For an amount such as {"unit": "kg", "value": 1.5}, returns the measure and the value in the canonical unit for that
    measure (eg ("Mass", 1500.0)), or None if the amount is missing or invalid (which schema validation will report)
    """
    if not isinstance(amount, dict):
        return None
    unit, value = amount.get("unit"), amount.get("value")
    if unit not in UNIT_TO_MEASURE or isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    measure = UNIT_TO_MEASURE[unit]
    return measure, value * UNIT_CONVERSIONS[measure][unit]


def describe_amount(amount: dict) -> str:
    return f"{amount['value']:g} {amount['unit']}"


def check_stock_purchases(root: dict, result: Result) -> None:
    for section, purchases in root.items():
        if not section.endswith("_stock_purchases") or not isinstance(purchases, list):
            continue
        for index, purchase in enumerate(purchases):
            if not isinstance(purchase, dict):
                continue
            path = f"/DotBeer/{section}/{index}"
            stock_uses = purchase.get("stock_uses", [])
            if not isinstance(stock_uses, list):
                stock_uses = []  # Schema validation will already have complained

            #
            # Dates
            #
            date_ordered  = parse_date(purchase.get("date_ordered"))
            date_received = parse_date(purchase.get("date_received"))
            if date_ordered and date_received and date_received < date_ordered:
                result.errors.append(f"{label(purchase, path)}: date_received {date_received} is before date_ordered "
                                     f"{date_ordered}")
            #
            # If the stock hasn't been received (yet), we can at least check it wasn't used before it was ordered
            #
            earliest, earliest_field = (date_received, "date_received") if date_received else \
                                       (date_ordered , "date_ordered" )
            if earliest:
                for use_index, use in enumerate(stock_uses):
                    use_date = parse_date(use.get("date")) if isinstance(use, dict) else None
                    if use_date and use_date < earliest:
                        result.errors.append(f"{path}/stock_uses/{use_index}: date {use_date} is before the "
                                             f"purchase's {earliest_field} {earliest}")

            #
            # Amounts: first check they all measure the same kind of thing, then that uses don't exceed what we have
            #
            amounts: list[tuple[str, dict, str, float]] = []  # (where, amount, measure, value in canonical units)
            for field_name in ("amount_ordered", "amount_received"):
                converted = amount_in_canonical_units(purchase.get(field_name))
                if converted:
                    amounts.append((f"{path}/{field_name}", purchase[field_name], *converted))
            for use_index, use in enumerate(stock_uses):
                converted = amount_in_canonical_units(use.get("amount_used")) if isinstance(use, dict) else None
                if converted:
                    amounts.append((f"{path}/stock_uses/{use_index}/amount_used", use["amount_used"], *converted))
            measures = {measure for _, _, measure, _ in amounts}
            if len(measures) > 1:
                result.errors.append(
                    f"{label(purchase, path)}: amounts must all be the same kind of measure, but there is a mix of "
                    f"{', '.join(sorted(m.lower() for m in measures))} (" +
                    "; ".join(f"{where.removeprefix(path + '/')} is {describe_amount(amount)}"
                              for where, amount, _, _ in amounts) + ")"
                )
                continue  # Can't meaningfully add up the uses

            available_field = "amount_received" if "amount_received" in purchase else "amount_ordered"
            available = amount_in_canonical_units(purchase.get(available_field))
            used = [(amount, value) for where, amount, _, value in amounts if "/stock_uses/" in where]
            if available and used:
                total_used = sum(value for _, value in used)
                if total_used > available[1] * (1 + STOCK_TOLERANCE):
                    unit = purchase[available_field]["unit"]
                    in_unit = total_used / UNIT_CONVERSIONS[available[0]][unit]
                    result.errors.append(
                        f"{label(purchase, path)}: stock uses total {in_unit:.6g} {unit}, which is more than the "
                        f"{describe_amount(purchase[available_field])} of {available_field}"
                    )


def check_since(root: dict, since_fields: SinceFields, result: Result) -> None:
    """
    Warns about any field that was added (per its x-since annotation) in a later version of the schema than the file's
    version.  This is only a warning because the file is valid against the current schema, but a strict reader that
    uses the file's version of the schema would reject it.
    """
    file_version = root.get("version")
    if not isinstance(file_version, str) or not VERSION_RE.match(file_version):
        return  # Schema validation will already have complained
    for path, obj in walk(root, "/DotBeer"):
        if not isinstance(obj, dict):
            continue
        for key in obj:
            since = since_fields.since_for(path, key)
            if since is not None and version_tuple(since) > version_tuple(file_version):
                result.warnings.append(f"{path}/{key}: field was added in version {since} of the schema, but the "
                                       f"file is version {file_version}")


#=======================================================================================================================
# Upgrades of files written for earlier versions of the schema
#=======================================================================================================================
def upgrade_amount_received(root: dict) -> list[str]:
    """
    Before version 1.3.0 of the schema, a stock purchase's amount_received was optional (and a purchase needed at least
    one of amount_ordered and amount_received).  From 1.3.0 it is required, with zero meaning "nothing received yet".
    So, where it is missing, we set it to the amount ordered if the stock has been received (ie there is a
    date_received), or zero (in the units of the amount ordered) if not.  This is the same as Brewken/Brewtarget do when
    reading such a file.
    """
    warnings: list[str] = []
    for section, purchases in root.items():
        if not section.endswith("_stock_purchases") or not isinstance(purchases, list):
            continue
        for index, purchase in enumerate(purchases):
            if not isinstance(purchase, dict) or "amount_received" in purchase:
                continue
            amount_ordered = purchase.get("amount_ordered")
            if not isinstance(amount_ordered, dict):
                continue  # Nothing we can do, so leave it to schema validation to complain
            path = f"/DotBeer/{section}/{index}"
            if "date_received" in purchase:
                purchase["amount_received"] = dict(amount_ordered)
                taken_to_be = f"the amount ordered ({describe_amount(amount_ordered)})"
            else:
                purchase["amount_received"] = {**amount_ordered, "value": 0}
                taken_to_be = "zero (ie nothing received yet, as there is no date_received)"
            warnings.append(f"{label(purchase, path)}: no amount_received (which was optional before version 1.3.0 of "
                            f"the schema), so taking it to be {taken_to_be}")
    return warnings


@dataclass
class Upgrade:
    # The schema version that made the change.  The upgrade is applied to files with an earlier version.
    version: str
    # Updates the "DotBeer" object of a file in place, and returns a warning for each change made
    apply: Callable[[dict], list[str]]


#
# Keep these in version order, so that each upgrade sees a file as it would be after the earlier ones
#
UPGRADES: list[Upgrade] = [
    Upgrade("1.3.0", upgrade_amount_received),
]


def apply_upgrades(document: Any, result: Result) -> None:
    root = document.get("DotBeer") if isinstance(document, dict) else None
    if not isinstance(root, dict):
        return  # Schema validation will complain
    file_version = root.get("version")
    if not isinstance(file_version, str) or not VERSION_RE.match(file_version):
        return  # Ditto
    for upgrade in UPGRADES:
        if version_tuple(file_version) < version_tuple(upgrade.version):
            result.warnings.extend(upgrade.apply(root))


def semantic_checks(document: Any, reference_fields: dict[str, str], since_fields: SinceFields,
                    declared_names: set[str], result: Result) -> None:
    root = document.get("DotBeer") if isinstance(document, dict) else None
    if not isinstance(root, dict):
        return  # Schema validation will already have complained
    defined = check_local_ids(root, result)
    check_references(root, defined, reference_fields, declared_names, result)
    check_addition_steps(root, defined, result)
    check_ranges(root, result)
    check_foundation_volume(root, result)
    check_default_batch_size(root, result)
    check_brew_log_dates(root, result)
    check_stock_purchases(root, result)
    check_since(root, since_fields, result)


#=======================================================================================================================
# Driver
#=======================================================================================================================
def validate_file(path: Path, validator: jsonschema.protocols.Validator, schema_version: str,
                  reference_fields: dict[str, str], since_fields: SinceFields,
                  declared_names: set[str]) -> Result:
    result = Result()
    try:
        document = JsoncParser.parse_file(str(path))
    except Exception as e:
        result.errors.append(f"cannot parse file: {e}")
        return result
    apply_upgrades(document, result)
    result.errors.extend(schema_errors(document, validator, declared_names))
    semantic_checks(document, reference_fields, since_fields, declared_names, result)
    root = document.get("DotBeer") if isinstance(document, dict) else None
    file_version = root.get("version") if isinstance(root, dict) else None
    if isinstance(file_version, str):
        result.file_version = file_version
    if isinstance(file_version, str) and file_version != schema_version:  # If not a string, schema already complained
        result.version_mismatch = (f"/DotBeer/version: file is version {file_version}, but the schema is version "
                                   f"{schema_version}")
    return result


def is_example(path: Path) -> bool:
    return path.resolve().is_relative_to(EXAMPLES_DIR.resolve())


def expected_results(path: Path) -> tuple[list[str], list[str], str | None]:
    """
    Reads the EXPECT-INVALID, EXPECT-WARNING and EXPECT-VERSION lines from the comment block at the top of the file
    """
    expected_errors: list[str] = []
    expected_warnings: list[str] = []
    expected_version: str | None = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            if not line.lstrip().startswith("//"):
                break
            if match := EXPECT_INVALID_RE.match(line):
                expected_errors.append(match.group(1))
            elif match := EXPECT_WARNING_RE.match(line):
                expected_warnings.append(match.group(1))
            elif match := EXPECT_VERSION_RE.match(line):
                expected_version = match.group(1)
    return expected_errors, expected_warnings, expected_version


def collect_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files.extend(sorted(p.rglob("*.beer")))
        elif p.is_file():
            files.append(p)
        else:
            sys.exit(f"No such file or directory: {p}")
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate dotBeer files against the schema and local-ID rules")
    parser.add_argument("paths", nargs="*", default=[str(REPO_ROOT / "examples")],
                        help=".beer files, or directories to search recursively (default: examples/)")
    parser.add_argument("--schema-dir", default=str(REPO_ROOT / "schema"),
                        help="directory containing the *.beer.schema files (default: schema/)")
    parser.add_argument("-q", "--quiet", action="store_true", help="only report files with unexpected results")
    args = parser.parse_args()

    root_schema, registry, schema_version = load_schemas(Path(args.schema_dir))

    ref_problems = check_schema_refs(registry)
    if ref_problems:
        print("SCHEMA ERROR: the schema files contain $refs that do not resolve:")
        for problem in ref_problems:
            print(f"    {problem}")
        return 2

    reference_fields, refers_to_problems = load_reference_fields(registry, root_schema)
    if refers_to_problems:
        print("SCHEMA ERROR: problems with x-refers-to annotations:")
        for problem in refers_to_problems:
            print(f"    {problem}")
        return 2

    since_fields, since_problems = load_since_fields(registry, root_schema, schema_version)
    if since_problems:
        print("SCHEMA ERROR: problems with x-since annotations:")
        for problem in since_problems:
            print(f"    {problem}")
        return 2

    unit_problems = check_unit_tables(registry)
    if unit_problems:
        print("SCHEMA ERROR: validate.py's unit tables are out of date:")
        for problem in unit_problems:
            print(f"    {problem}")
        return 2
    declared_names = declared_property_names(registry)

    validator_class = jsonschema.validators.validator_for(root_schema)
    validator_class.check_schema(root_schema)
    validator = validator_class(root_schema, registry=registry, format_checker=validator_class.FORMAT_CHECKER)

    for warning in check_format_support(registry, validator_class.FORMAT_CHECKER):
        print(f"WARNING: {warning}")

    files = collect_files(args.paths)
    if not files:
        print("No .beer files found")
        return 1

    num_unexpected = 0
    for path in files:
        result = validate_file(path, validator, schema_version, reference_fields, since_fields, declared_names)
        expectations, expected_warnings, expected_version = expected_results(path)
        try:
            shown = path.resolve().relative_to(Path.cwd())
        except ValueError:
            shown = path

        if not expectations:
            ok = not result.errors
            status = "PASS" if ok else "FAIL"
        elif not result.errors:
            ok, status = False, "FAIL (expected to be invalid, but passed validation)"
        else:
            missing = [x for x in expectations if not any(x in e for e in result.errors)]
            ok = not missing
            status = ("PASS (invalid, as expected)" if ok else
                      "FAIL (invalid, but not for the expected reason: " + "; ".join(f'"{m}"' for m in missing) + ")")

        if ok and expected_warnings:
            missing_warnings = [x for x in expected_warnings if not any(x in w for w in result.warnings)]
            if missing_warnings:
                ok = False
                status = "FAIL (expected warnings not given: " + "; ".join(f'"{m}"' for m in missing_warnings) + ")"
            elif not expectations:
                status = "PASS (with warnings, as expected)"

        #
        # A version mismatch fails an example even if the example is meant to be invalid (otherwise the "expected"
        # errors would hide it), unless the example says it is deliberately at that version.  For any other file, it's
        # just a warning.
        #
        if expected_version is not None:
            file_version = result.file_version
            if file_version != expected_version:
                ok = False
                status = (f"FAIL (expected version {expected_version}, but file is version {file_version})")
        if result.version_mismatch:
            if is_example(path) and expected_version is None:
                ok = False
                status = "FAIL (example is not at the current schema version)"
                result.errors.insert(0, result.version_mismatch)
            else:
                result.warnings.insert(0, result.version_mismatch)

        if not ok:
            num_unexpected += 1
        if ok and args.quiet:
            continue
        print(f"{status}: {shown}")
        #
        # For files that are meant to be invalid, only show the errors if something went wrong
        #
        if not ok or not expectations:
            for error in result.errors:
                print(f"    error: {error}")
        #
        # Similarly, for files that are meant to give warnings, only show the warnings if something went wrong (but
        # always show a version mismatch warning, as that is not something such a file is testing)
        #
        for warning in result.warnings:
            if not ok or not expected_warnings or warning == result.version_mismatch:
                print(f"    warning: {warning}")

    print(f"\n{len(files)} file(s) checked, {num_unexpected} with unexpected results")
    return 1 if num_unexpected else 0


if __name__ == "__main__":
    sys.exit(main())
