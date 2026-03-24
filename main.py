import ifcopenshell
import ifcopenshell.geom
import json
from dataclasses import dataclass, asdict
from typing import List, Tuple, Optional


# -----------------------------
# ДЕРЕК ҚҰРЫЛЫМДАРЫ
# -----------------------------
@dataclass
class ElementBox:
    global_id: str
    ifc_type: str
    name: str
    bbox_min: Tuple[float, float, float]
    bbox_max: Tuple[float, float, float]


@dataclass
class ClashResult:
    element_1_id: str
    element_1_type: str
    element_1_name: str
    element_2_id: str
    element_2_type: str
    element_2_name: str
    clash_type: str
    severity: int
    probability: int
    impact: int
    risk_score: int
    risk_level: str
    explanation: str


# -----------------------------
# IFC ГЕОМЕТРИЯ БАСТАПҚЫ БАПТАУ
# -----------------------------
def create_geom_settings():
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    return settings


# -----------------------------
# BOUNDING BOX ЕСЕПТЕУ
# -----------------------------
def get_bbox_from_shape(vertices: List[float]) -> Optional[Tuple[Tuple[float, float, float], Tuple[float, float, float]]]:
    if not vertices or len(vertices) < 3:
        return None

    xs = vertices[0::3]
    ys = vertices[1::3]
    zs = vertices[2::3]

    bbox_min = (min(xs), min(ys), min(zs))
    bbox_max = (max(xs), max(ys), max(zs))
    return bbox_min, bbox_max


def extract_elements_with_bbox(model, ifc_types: List[str]) -> List[ElementBox]:
    settings = create_geom_settings()
    elements_with_boxes = []

    for ifc_type in ifc_types:
        elements = model.by_type(ifc_type)

        for elem in elements:
            try:
                shape = ifcopenshell.geom.create_shape(settings, elem)
                verts = shape.geometry.verts
                bbox = get_bbox_from_shape(verts)

                if bbox is None:
                    continue

                bbox_min, bbox_max = bbox

                elements_with_boxes.append(
                    ElementBox(
                        global_id=getattr(elem, "GlobalId", "БЕЛГІСІЗ"),
                        ifc_type=ifc_type,
                        name=getattr(elem, "Name", ifc_type) or ifc_type,
                        bbox_min=bbox_min,
                        bbox_max=bbox_max,
                    )
                )
            except Exception:
                continue

    return elements_with_boxes


# -----------------------------
# ҚИЫЛЫСУДЫ ТЕКСЕРУ
# -----------------------------
def bboxes_intersect(a: ElementBox, b: ElementBox) -> bool:
    return (
        a.bbox_min[0] <= b.bbox_max[0] and a.bbox_max[0] >= b.bbox_min[0] and
        a.bbox_min[1] <= b.bbox_max[1] and a.bbox_max[1] >= b.bbox_min[1] and
        a.bbox_min[2] <= b.bbox_max[2] and a.bbox_max[2] >= b.bbox_min[2]
    )


# -----------------------------
# ТӘУЕКЕЛДІ ЕСЕПТЕУ
# -----------------------------
def calculate_risk(severity: int, probability: int, impact: int) -> Tuple[int, str]:
    score = severity * probability * impact

    if score >= 15:
        level = "ЖОҒАРЫ"
    elif score >= 8:
        level = "ОРТАША"
    else:
        level = "ТӨМЕН"

    return score, level


def classify_clash(elem1: ElementBox, elem2: ElementBox) -> Tuple[str, int, int, int, str]:
    pair = {elem1.ifc_type, elem2.ifc_type}

    if pair == {"IfcBeam", "IfcPipeSegment"}:
        clash_type = "Құрылым vs Құбыр"
        severity = 4
        probability = 3
        impact = 4
        explanation = "Құбыр балкамен қиылысады. Бұл конструкцияның әлсіреуіне немесе монтаж қиындығына әкелуі мүмкін."
    elif pair == {"IfcBeam", "IfcDuctSegment"}:
        clash_type = "Құрылым vs Желдету"
        severity = 4
        probability = 3
        impact = 4
        explanation = "Ауа арнасы балкамен қиылысады. Монтаж кезінде өзгерістер қажет болуы мүмкін."
    elif pair == {"IfcColumn", "IfcPipeSegment"}:
        clash_type = "Бағана vs Құбыр"
        severity = 5
        probability = 2
        impact = 4
        explanation = "Құбыр бағанамен қиылысады. Бұл өте қауіпті құрылымдық мәселе болуы мүмкін."
    else:
        clash_type = "Жалпы қате"
        severity = 3
        probability = 2
        impact = 3
        explanation = "Элементтер арасында қиылысу анықталды. Қосымша тексеру қажет."

    return clash_type, severity, probability, impact, explanation


# -----------------------------
# ҚАТЕЛІКТЕРДІ ІЗДЕУ
# -----------------------------
def find_clashes(group_1: List[ElementBox], group_2: List[ElementBox]) -> List[ClashResult]:
    clashes = []

    for elem1 in group_1:
        for elem2 in group_2:
            if elem1.global_id == elem2.global_id:
                continue

            if bboxes_intersect(elem1, elem2):
                clash_type, severity, probability, impact, explanation = classify_clash(elem1, elem2)
                risk_score, risk_level = calculate_risk(severity, probability, impact)

                clashes.append(
                    ClashResult(
                        element_1_id=elem1.global_id,
                        element_1_type=elem1.ifc_type,
                        element_1_name=elem1.name,
                        element_2_id=elem2.global_id,
                        element_2_type=elem2.ifc_type,
                        element_2_name=elem2.name,
                        clash_type=clash_type,
                        severity=severity,
                        probability=probability,
                        impact=impact,
                        risk_score=risk_score,
                        risk_level=risk_level,
                        explanation=explanation,
                    )
                )

    return clashes


# -----------------------------
# НӘТИЖЕНІ САҚТАУ
# -----------------------------
def save_results_to_json(results: List[ClashResult], output_file: str):
    with open(output_file, "w", encoding="utf-8") as f:
        json.dump([asdict(r) for r in results], f, ensure_ascii=False, indent=2)


# -----------------------------
# НЕГІЗГІ БАҒДАРЛАМА
# -----------------------------
def main():
    ifc_file = "model.ifc"
    output_file = "svs_results.json"

    print(f"[АҚПАРАТ] IFC файлы ашылуда: {ifc_file}")
    model = ifcopenshell.open(ifc_file)

    structural_types = ["IfcBeam", "IfcColumn"]
    mep_types = ["IfcPipeSegment", "IfcDuctSegment"]

    print("[АҚПАРАТ] Құрылымдық элементтер жүктелуде...")
    structural_elements = extract_elements_with_bbox(model, structural_types)
    print(f"[АҚПАРАТ] Табылған құрылым элементтері саны: {len(structural_elements)}")

    print("[АҚПАРАТ] Инженерлік элементтер жүктелуде...")
    mep_elements = extract_elements_with_bbox(model, mep_types)
    print(f"[АҚПАРАТ] Табылған инженерлік элементтер саны: {len(mep_elements)}")

    print("[АҚПАРАТ] Қиылыстар ізделуде...")
    clashes = find_clashes(structural_elements, mep_elements)

    print(f"[АҚПАРАТ] Табылған қателіктер саны: {len(clashes)}")

    for i, clash in enumerate(clashes[:10], start=1):
        print(f"\n--- Қате #{i} ---")
        print(f"{clash.element_1_type} ({clash.element_1_name}) <-> {clash.element_2_type} ({clash.element_2_name})")
        print(f"Түрі: {clash.clash_type}")
        print(f"Тәуекел ұпайы: {clash.risk_score}")
        print(f"Деңгейі: {clash.risk_level}")
        print(f"Түсіндірме: {clash.explanation}")

    save_results_to_json(clashes, output_file)
    print(f"\n[АҚПАРАТ] Нәтижелер сақталды: {output_file}")


if __name__ == "__main__":
    main()