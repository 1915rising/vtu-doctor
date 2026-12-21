# vtu-doctor

A stdlib-only Python CLI that sanity-checks VTU files (the XML
UnstructuredGrid format from VTK) before they go into a pipeline,
a viewer, or a bug report. It catches the structural mistakes that
make other tools fail with unhelpful errors: counts that do not
match the arrays, connectivity pointing at points that do not exist,
offsets that do not line up with the connectivity array.

## Usage

```bash
python3 vtu_doctor.py mesh.vtu
python3 vtu_doctor.py meshes/
python3 vtu_doctor.py --format json mesh.vtu
python3 vtu_doctor.py --strict mesh.vtu
```

Folders are scanned recursively for `.vtu` files.

## Checks

- XML is well formed, root is `VTKFile` with `type="UnstructuredGrid"`,
  and at least one `Piece` is present.
- `NumberOfPoints` / `NumberOfCells` are present and non-negative.
- Points array exists, has 3 components, and holds exactly
  `NumberOfPoints` tuples.
- Cells arrays `connectivity`, `offsets`, and `types` are all present.
- Offsets hold one entry per cell, are monotonically increasing, and
  the last offset equals the connectivity length.
- Every connectivity index is inside `[0, NumberOfPoints)`.
- Cell type ids are in the common VTK set (warning for unknown ids).
- PointData and CellData arrays hold one tuple per point / cell, and
  their value counts are divisible by their component counts.
- DataArray types are known VTK types and ascii values parse as
  that type.

## Exit codes

- `0` - no errors (warnings may still be printed)
- `1` - at least one error, or any warning under `--strict`
- `2` - usage error, a missing input file, or no `.vtu` files found

## Tests

```bash
python3 -m pytest tests
```

29 tests build small VTU documents in memory, break them one way at
a time, and cover the CLI exit codes and JSON output.

## Tested envelope

- Python 3.10+ on Linux, standard library only, no dependencies.
- Value-level checks cover DataArrays stored with `format="ascii"`.
  Arrays stored as `binary` or `appended` get a warning and their
  headers are checked, but their values are not decoded or counted.
- This is a structural checker, not a full VTK validator: it does not
  verify per-cell vertex counts against cell types, geometry quality,
  field data, or appended-data offsets.
- It reads files only. It does not modify, convert, or repair VTU files.

## License

MIT
