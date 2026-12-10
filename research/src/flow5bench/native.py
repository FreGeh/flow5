"""Materialize the XML consumed by flow5's script reader."""

from pathlib import Path
from xml.etree import ElementTree as ET

from .config import Mesh, RunSpec


def write_inputs(mesh: Mesh, spec: RunSpec, inputs: Path, raw: Path) -> Path:
    if mesh.plane is None or mesh.polar is None:
        raise ValueError("Script mode requires plane and polar XML inputs")
    polar = ET.parse(mesh.polar)
    settings = polar.find("Polar")
    if settings is None:
        raise ValueError("Expected a native xflPlanePolar template")
    for tag, value in {
        "Plane_Name": mesh.name,
        "Polar_Name": "benchmark",
        "Type": "FIXEDSPEEDPOLAR",
        "Method": {"linear": "TRILINEAR", "uniform": "TRIUNIFORM"}[spec.method],
        "Thin_Surfaces": "false",
    }.items():
        element = settings.find(tag)
        if element is None:
            element = ET.SubElement(settings, tag)
        element.text = value
    velocity = settings.find(".//Fixed_Velocity")
    viscous = settings.find(".//Is_Viscous_Analysis")
    if velocity is None or viscous is None:
        raise ValueError(
            "Polar template must declare fixed velocity and viscous analysis"
        )
    unit = float(polar.getroot().findtext("Units/speed_unit_to_ms", "1"))
    velocity.text = str(spec.speed / unit)
    viscous.text = "false"
    polar_path = inputs / "polar.xml"
    polar.write(polar_path, encoding="utf-8", xml_declaration=True)

    root = ET.Element("xflscript", version="1.0")
    metadata = ET.SubElement(root, "Metadata")
    dirs = ET.SubElement(metadata, "Directories")
    ET.SubElement(dirs, "output_dir").text = str(raw)
    ET.SubElement(metadata, "project_file_name").text = "benchmark.fl5"
    ET.SubElement(metadata, "make_project_file").text = "false"
    ET.SubElement(metadata, "Double_Precision").text = "true"
    threads = ET.SubElement(metadata, "MultiThreading")
    ET.SubElement(threads, "Allow_Multithreading").text = "true"
    ET.SubElement(threads, "max_threads").text = str(spec.threads)
    plane = ET.SubElement(root, "Plane_analysis")
    definitions = ET.SubElement(plane, "Plane_Definition_Files")
    ET.SubElement(definitions, "Plane_File_Name").text = str(mesh.plane)
    analyses = ET.SubElement(plane, "Plane_Analysis_Files")
    ET.SubElement(analyses, "Analysis_File_Name").text = str(polar_path)
    data = ET.SubElement(plane, "Plane_Analysis_Data")
    ET.SubElement(data, "T12_Range").text = f"{spec.alpha},{spec.alpha},1"
    output = ET.SubElement(plane, "Plane_Analysis_Output")
    for tag in (
        "make_oppoints",
        "make_oppoints_text_file",
        "export_oppoint_Cp",
        "export_stl_mesh",
    ):
        ET.SubElement(output, tag).text = "true"
    ET.SubElement(output, "Compute_derivatives").text = "false"
    script = inputs / "script.xml"
    ET.ElementTree(root).write(script, encoding="utf-8", xml_declaration=True)
    return script
