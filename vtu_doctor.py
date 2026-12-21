#!/usr/bin/env python3
"""Sanity-check VTU (VTK UnstructuredGrid XML) files.

Stdlib only. Validates the XML container, piece counts, points,
connectivity / offsets / types consistency, and data array lengths
for arrays stored in ascii format. Binary and appended arrays are
reported as warnings: their headers are checked, their values are not
decoded.
"""
import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

KNOWN_TYPES = {
    "Int8", "UInt8", "Int16", "UInt16", "Int32", "UInt32",
    "Int64", "UInt64", "Float32", "Float64",
}
INT_TYPES = {t for t in KNOWN_TYPES if "Float" not in t}
# VTK cell type ids in common use (empty, vertex, line, triangle,
# quad, tetra, hexahedron, wedge, pyramid, polygons and polyhedra).
KNOWN_CELL_TYPES = {0, 1, 3, 5, 7, 9, 10, 11, 12, 13, 14, 42, 51}


class Issue:
    def __init__(self, level, message):
        self.level = level
        self.message = message

    def to_dict(self):
        return {"level": self.level, "message": self.message}


def _numbers(text):
    return (text or "").split()


def _parse_numbers(text, dtype):
    toks = _numbers(text)
    if dtype in INT_TYPES:
        return [int(t) for t in toks]
    return [float(t) for t in toks]


def _check_data_array(arr, issues, context):
    name = arr.get("Name", "?")
    dtype = arr.get("type", "")
    fmt = arr.get("format", "ascii")
    ncomp = arr.get("NumberOfComponents", "1")
    if dtype not in KNOWN_TYPES:
        issues.append(Issue("error", f"{context} '{name}': unknown type '{dtype}'"))
    try:
        ncomp_i = int(ncomp)
        if ncomp_i < 1:
            raise ValueError
    except ValueError:
        issues.append(Issue("error", f"{context} '{name}': bad NumberOfComponents '{ncomp}'"))
        ncomp_i = 1
    if fmt not in ("ascii", "binary", "appended"):
        issues.append(Issue("error", f"{context} '{name}': unknown format '{fmt}'"))
        return None, ncomp_i
    if fmt != "ascii":
        issues.append(Issue("warning", f"{context} '{name}': format '{fmt}' values not decoded"))
        return None, ncomp_i
    try:
        values = _parse_numbers(arr.text, dtype)
    except (ValueError, TypeError):
        issues.append(Issue("error", f"{context} '{name}': values do not parse as {dtype}"))
        return None, ncomp_i
    return values, ncomp_i


def _check_sized_array(arr, issues, context, expected_tuples=None):
    values, ncomp = _check_data_array(arr, issues, context)
    if values is None:
        return None
    if len(values) % ncomp != 0:
        issues.append(Issue(
            "error",
            f"{context} '{arr.get('Name', '?')}': {len(values)} values not divisible "
            f"by {ncomp} components"))
        return values
    if expected_tuples is not None and len(values) // ncomp != expected_tuples:
        issues.append(Issue(
            "error",
            f"{context} '{arr.get('Name', '?')}': has {len(values) // ncomp} tuples, "
            f"expected {expected_tuples}"))
    return values


def check_piece(piece, issues):
    summary = {"points": 0, "cells": 0}
    try:
        n_points = int(piece.get("NumberOfPoints", ""))
        n_cells = int(piece.get("NumberOfCells", ""))
        if n_points < 0 or n_cells < 0:
            raise ValueError
    except ValueError:
        issues.append(Issue("error", "Piece: missing or invalid NumberOfPoints/NumberOfCells"))
        return summary
    summary["points"] = n_points
    summary["cells"] = n_cells

    points_el = piece.find("Points")
    if points_el is None or len(points_el) == 0:
        issues.append(Issue("error", "Piece: no Points DataArray"))
    else:
        arr = points_el[0]
        _, ncomp = _check_data_array(arr, issues, "Points")
        if ncomp != 3:
            issues.append(Issue("error", f"Points: NumberOfComponents is {ncomp}, expected 3"))
        _check_sized_array(arr, issues, "Points", expected_tuples=n_points)

    conn = offsets = types = None
    cells_el = piece.find("Cells")
    if cells_el is None:
        issues.append(Issue("error", "Piece: no Cells element"))
    else:
        by_name = {}
        for arr in cells_el.findall("DataArray"):
            by_name[arr.get("Name", "")] = arr
        for needed in ("connectivity", "offsets", "types"):
            if needed not in by_name:
                issues.append(Issue("error", f"Cells: missing '{needed}' DataArray"))
        if "connectivity" in by_name:
            conn = _check_sized_array(by_name["connectivity"], issues, "Cells")
        if "offsets" in by_name:
            offsets = _check_sized_array(by_name["offsets"], issues, "Cells",
                                         expected_tuples=n_cells)
        if "types" in by_name:
            types = _check_sized_array(by_name["types"], issues, "Cells",
                                       expected_tuples=n_cells)

    if offsets is not None:
        prev = 0
        for off in offsets:
            if off < prev:
                issues.append(Issue("error", "Cells offsets: not monotonically increasing"))
                break
            prev = off
        if conn is not None and offsets and offsets[-1] != len(conn):
            issues.append(Issue(
                "error",
                f"Cells offsets: last offset {offsets[-1]} != connectivity length {len(conn)}"))
        if n_cells == 0 and offsets:
            issues.append(Issue("error", "Cells offsets: present but NumberOfCells is 0"))
    if conn is not None:
        for idx in conn:
            if idx < 0 or idx >= n_points:
                issues.append(Issue(
                    "error", f"Cells connectivity: point index {idx} out of range "
                             f"[0, {n_points})"))
                break
    if types is not None:
        for t in types:
            if int(t) not in KNOWN_CELL_TYPES:
                issues.append(Issue("warning", f"Cells types: unknown VTK cell type {int(t)}"))
                break

    for section, count in (("PointData", n_points), ("CellData", n_cells)):
        el = piece.find(section)
        if el is None:
            continue
        for arr in el.findall("DataArray"):
            _check_sized_array(arr, issues, section, expected_tuples=count)
    return summary


def check_file(path):
    issues = []
    summary = {"file": str(path), "points": 0, "cells": 0, "pieces": 0}
    try:
        tree = ET.parse(path)
    except ET.ParseError as exc:
        issues.append(Issue("error", f"XML parse error: {exc}"))
        return summary, issues
    except OSError as exc:
        issues.append(Issue("error", f"cannot read file: {exc}"))
        return summary, issues
    root = tree.getroot()
    if root.tag != "VTKFile":
        issues.append(Issue("error", f"root element is '{root.tag}', expected 'VTKFile'"))
        return summary, issues
    if root.get("type") != "UnstructuredGrid":
        issues.append(Issue(
            "error", f"VTKFile type is '{root.get('type')}', expected 'UnstructuredGrid'"))
    grid = root.find("UnstructuredGrid")
    if grid is None:
        issues.append(Issue("error", "no UnstructuredGrid element"))
        return summary, issues
    pieces = grid.findall("Piece")
    if not pieces:
        issues.append(Issue("error", "UnstructuredGrid has no Piece elements"))
    summary["pieces"] = len(pieces)
    for piece in pieces:
        s = check_piece(piece, issues)
        summary["points"] += s["points"]
        summary["cells"] += s["cells"]
    return summary, issues


def collect_paths(inputs):
    out = []
    for raw in inputs:
        p = Path(raw)
        if p.is_dir():
            out.extend(sorted(p.rglob("*.vtu")))
        else:
            out.append(p)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sanity-check VTU files.")
    ap.add_argument("paths", nargs="+", help="VTU files or folders to scan")
    ap.add_argument("--format", choices=("text", "json"), default="text")
    ap.add_argument("--strict", action="store_true", help="warnings also fail")
    args = ap.parse_args(argv)

    paths = collect_paths(args.paths)
    if not paths:
        print("no .vtu files found", file=sys.stderr)
        return 2
    results = []
    any_error = False
    any_warning = False
    for p in paths:
        if not p.is_file():
            print(f"not a file: {p}", file=sys.stderr)
            return 2
        summary, issues = check_file(p)
        results.append({"summary": summary, "issues": [i.to_dict() for i in issues]})
        for i in issues:
            if i.level == "error":
                any_error = True
            else:
                any_warning = True
    if args.format == "json":
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            s = r["summary"]
            errs = sum(1 for i in r["issues"] if i["level"] == "error")
            warns = sum(1 for i in r["issues"] if i["level"] == "warning")
            status = "ERROR" if errs else ("WARN" if warns else "OK")
            print(f"{status} {s['file']}: {s['pieces']} piece(s), "
                  f"{s['points']} point(s), {s['cells']} cell(s), "
                  f"{errs} error(s), {warns} warning(s)")
            for i in r["issues"]:
                print(f"  {i['level']}: {i['message']}")
    if any_error or (args.strict and any_warning):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
