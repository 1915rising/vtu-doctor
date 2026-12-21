import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from vtu_doctor import check_file, main

VALID = """<?xml version="1.0"?>
<VTKFile type="UnstructuredGrid" version="0.1" byte_order="LittleEndian">
  <UnstructuredGrid>
    <Piece NumberOfPoints="4" NumberOfCells="1">
      <Points>
        <DataArray type="Float32" NumberOfComponents="3" format="ascii">
          0 0 0  1 0 0  1 1 0  0 1 0
        </DataArray>
      </Points>
      <Cells>
        <DataArray type="Int32" Name="connectivity" format="ascii">0 1 2 3</DataArray>
        <DataArray type="Int32" Name="offsets" format="ascii">4</DataArray>
        <DataArray type="UInt8" Name="types" format="ascii">7</DataArray>
      </Cells>
      <PointData>
        <DataArray type="Float64" Name="temp" format="ascii">1.0 2.0 3.0 4.0</DataArray>
      </PointData>
      <CellData>
        <DataArray type="Int32" Name="region" format="ascii">5</DataArray>
      </CellData>
    </Piece>
  </UnstructuredGrid>
</VTKFile>
"""


def write(tmp_path, text, name="mesh.vtu"):
    p = tmp_path / name
    p.write_text(text)
    return p


def levels(issues):
    return [i.level for i in issues]


def test_valid_file_is_clean(tmp_path):
    summary, issues = check_file(write(tmp_path, VALID))
    assert issues == []
    assert summary["points"] == 4
    assert summary["cells"] == 1
    assert summary["pieces"] == 1


def test_malformed_xml(tmp_path):
    _, issues = check_file(write(tmp_path, "<VTKFile><oops>"))
    assert "error" in levels(issues)


def test_wrong_root(tmp_path):
    _, issues = check_file(write(tmp_path, "<NotVTK/>"))
    assert any("VTKFile" in i.message for i in issues)


def test_wrong_grid_type(tmp_path):
    text = VALID.replace('type="UnstructuredGrid"', 'type="PolyData"')
    _, issues = check_file(write(tmp_path, text))
    assert any("UnstructuredGrid" in i.message for i in issues)


def test_missing_piece_counts(tmp_path):
    text = VALID.replace(' NumberOfPoints="4"', "")
    _, issues = check_file(write(tmp_path, text))
    assert any("NumberOfPoints" in i.message for i in issues)


def test_points_count_mismatch(tmp_path):
    text = VALID.replace("0 1 0\n", "")
    # remove one point worth of coordinates (3 values)
    text = text.replace("0 0 0  1 0 0  1 1 0  0 1 0", "0 0 0  1 0 0  1 1 0")
    _, issues = check_file(write(tmp_path, text))
    assert any("Points" in i.message for i in issues)


def test_points_wrong_components(tmp_path):
    text = VALID.replace('NumberOfComponents="3"', 'NumberOfComponents="2"')
    _, issues = check_file(write(tmp_path, text))
    assert any("expected 3" in i.message for i in issues)


def test_connectivity_out_of_range(tmp_path):
    text = VALID.replace(">0 1 2 3<", ">0 1 2 9<")
    _, issues = check_file(write(tmp_path, text))
    assert any("out of range" in i.message for i in issues)


def test_connectivity_negative(tmp_path):
    text = VALID.replace(">0 1 2 3<", ">0 1 2 -1<")
    _, issues = check_file(write(tmp_path, text))
    assert any("out of range" in i.message for i in issues)


def test_offsets_not_last_connectivity(tmp_path):
    text = VALID.replace('Name="offsets" format="ascii">4<',
                         'Name="offsets" format="ascii">3<')
    _, issues = check_file(write(tmp_path, text))
    assert any("last offset" in i.message for i in issues)


def test_offsets_not_monotonic(tmp_path):
    text = VALID.replace('NumberOfCells="1"', 'NumberOfCells="2"')
    text = text.replace('Name="offsets" format="ascii">4<',
                          'Name="offsets" format="ascii">4 2<')
    text = text.replace('Name="types" format="ascii">7<',
                          'Name="types" format="ascii">7 7<')
    text = text.replace('Name="region" format="ascii">5<',
                          'Name="region" format="ascii">5 6<')
    _, issues = check_file(write(tmp_path, text))
    assert any("monotonically" in i.message for i in issues)


def test_offsets_count_mismatch(tmp_path):
    text = VALID.replace('Name="offsets" format="ascii">4<',
                           'Name="offsets" format="ascii">2 4<')
    _, issues = check_file(write(tmp_path, text))
    assert any("offsets" in i.message for i in issues)


def test_missing_cells_array(tmp_path):
    text = VALID.replace(
        '<DataArray type="UInt8" Name="types" format="ascii">7</DataArray>', "")
    _, issues = check_file(write(tmp_path, text))
    assert any("missing 'types'" in i.message for i in issues)


def test_unknown_cell_type_warns_only(tmp_path):
    text = VALID.replace('Name="types" format="ascii">7<',
                           'Name="types" format="ascii">99<')
    _, issues = check_file(write(tmp_path, text))
    assert levels(issues) == ["warning"]


def test_unknown_data_type(tmp_path):
    text = VALID.replace('type="Float64" Name="temp"', 'type="Float128" Name="temp"')
    _, issues = check_file(write(tmp_path, text))
    assert any("unknown type" in i.message for i in issues)


def test_point_data_wrong_length(tmp_path):
    text = VALID.replace(">1.0 2.0 3.0 4.0<", ">1.0 2.0 3.0<")
    _, issues = check_file(write(tmp_path, text))
    assert any("temp" in i.message for i in issues)


def test_cell_data_wrong_length(tmp_path):
    text = VALID.replace('Name="region" format="ascii">5<',
                           'Name="region" format="ascii">5 6<')
    _, issues = check_file(write(tmp_path, text))
    assert any("region" in i.message for i in issues)


def test_values_not_parseable(tmp_path):
    text = VALID.replace(">1.0 2.0 3.0 4.0<", ">a b c d<")
    _, issues = check_file(write(tmp_path, text))
    assert any("do not parse" in i.message for i in issues)


def test_binary_format_warns_not_errors(tmp_path):
    text = VALID.replace('Name="temp" format="ascii">1.0 2.0 3.0 4.0',
                           'Name="temp" format="binary">AAAA')
    _, issues = check_file(write(tmp_path, text))
    assert levels(issues) == ["warning"]
    assert any("not decoded" in i.message for i in issues)


def test_multi_component_divisibility(tmp_path):
    text = VALID.replace(">1.0 2.0 3.0 4.0<",
                           ">1.0 2.0 3.0<").replace(
        'type="Float64" Name="temp"', 'type="Float64" NumberOfComponents="2" Name="temp"')
    _, issues = check_file(write(tmp_path, text))
    assert any("not divisible" in i.message for i in issues)


def test_no_pieces(tmp_path):
    text = ('<VTKFile type="UnstructuredGrid"><UnstructuredGrid>'
            "</UnstructuredGrid></VTKFile>")
    _, issues = check_file(write(tmp_path, text))
    assert any("no Piece" in i.message for i in issues)


def test_missing_file(tmp_path):
    _, issues = check_file(tmp_path / "nope.vtu")
    assert "error" in levels(issues)


def test_cli_clean_exit_zero(tmp_path, capsys):
    p = write(tmp_path, VALID)
    assert main([str(p)]) == 0
    assert "OK" in capsys.readouterr().out


def test_cli_error_exit_one(tmp_path):
    p = write(tmp_path, VALID.replace(">0 1 2 3<", ">0 1 2 9<"))
    assert main([str(p)]) == 1


def test_cli_missing_file_exit_two(tmp_path):
    assert main([str(tmp_path / "nope.vtu")]) == 2


def test_cli_json_output(tmp_path, capsys):
    p = write(tmp_path, VALID)
    assert main(["--format", "json", str(p)]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["summary"]["points"] == 4
    assert data[0]["issues"] == []


def test_cli_folder_scan(tmp_path):
    write(tmp_path, VALID, "a.vtu")
    write(tmp_path, VALID, "b.vtu")
    assert main([str(tmp_path)]) == 0


def test_cli_empty_folder_exit_two(tmp_path):
    assert main([str(tmp_path)]) == 2


def test_cli_strict_turns_warnings_into_failure(tmp_path):
    text = VALID.replace('Name="types" format="ascii">7<',
                           'Name="types" format="ascii">99<')
    p = write(tmp_path, text)
    assert main([str(p)]) == 0
    assert main(["--strict", str(p)]) == 1
