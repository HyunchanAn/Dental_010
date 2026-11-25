from typing import Any, Dict, List, Optional, Sequence, Set, Union
import numpy as np

from dental_core.schemas.panorama_contract import (
    DECIDUOUS_FDI,
    PERMANENT_FDI,
    SUPERNUMERARY_FDI,
    PanoramaHiTLDocument,
    ToothAnnotation,
)

ALL_PERMANENT_FDI: Set[int] = set(PERMANENT_FDI)
POSTERIOR_DISTAL_TEETH: Set[int] = {18, 28, 38, 48, 17, 27, 37, 47}

DECIDUOUS_TO_PERMANENT_MAP: Dict[int, int] = {
    51: 11, 52: 12, 53: 13, 54: 14, 55: 15,
    61: 21, 62: 22, 63: 23, 64: 24, 65: 25,
    71: 31, 72: 32, 73: 33, 74: 34, 75: 35,
    81: 41, 82: 42, 83: 43, 84: 44, 85: 45,
}


def estimate_dynamic_midline_x(
    detected_fdi_labels: List[int],
    boxes: List[List[float]],
    img_width: int = 1024,
) -> float:
    """
    Estimates the dental arch midline X-coordinate dynamically from central incisors
    (FDI 11, 21, 31, 41) if available, falling back to the median X-center of permanent boxes
    or img_width / 2.0.
    """
    if not boxes:
        return float(img_width) / 2.0

    central_xs = []
    perm_xs = []
    all_xs = []
    for fdi, box in zip(detected_fdi_labels, boxes):
        cx = (float(box[0]) + float(box[2])) / 2.0
        all_xs.append(cx)
        if int(fdi) in ALL_PERMANENT_FDI:
            perm_xs.append(cx)
        if int(fdi) in {11, 21, 31, 41}:
            central_xs.append(cx)

    if central_xs:
        return float(np.mean(central_xs))
    if perm_xs:
        return float(np.median(perm_xs))
    if all_xs:
        return float(np.median(all_xs))
    return float(img_width) / 2.0


def verify_missing_teeth(
    detected_fdi_labels: List[int],
    boxes: List[List[float]],
    img_width: int = 1024,
    img_height: int = 512,
    midline_x: Optional[float] = None,
    min_teeth_guard: int = 8,
    r_gap_threshold: float = 1.55,
    gap_ratio_threshold: float = 1.55,
) -> Dict[str, Any]:
    """
    Unified 2-stage missing tooth heuristic combining:
    1) Set-difference candidate identification against 32 permanent FDI teeth.
    2) Supernumerary/deciduous separation so non-permanent boxes do not skew gap widths.
    3) Minimum detected teeth safety guard (< 8 permanent teeth -> defer verification).
    4) Posterior distal tooth isolation (FDI #17/#18/#27/#28/#37/#38/#47/#48 -> uncertain_missing).
    5) Dynamic midline estimation and adjacent tooth center-to-center gap ratio verification
       (r_gap >= 1.55 or local gap_ratio >= 1.55 * mean adjacent width).
    """
    detected_set = set(int(x) for x in detected_fdi_labels if int(x) != 0)
    candidate_missing = sorted(list(ALL_PERMANENT_FDI - detected_set))
    supernumerary = sorted(list(detected_set - ALL_PERMANENT_FDI - DECIDUOUS_FDI))

    if not boxes or len(boxes) == 0:
        return {
            "verified_missing": [],
            "uncertain_missing": candidate_missing,
            "supernumerary_or_error": supernumerary,
            "midline_x": float(midline_x) if midline_x is not None else float(img_width) / 2.0,
            "details": [
                {
                    "status": "UNVERIFIED_NO_TEETH_DETECTED",
                    "reason": "No teeth detected in image. Missing teeth analysis requires teeth boundaries.",
                }
            ],
        }

    perm_pairs = [
        (int(fdi), [float(c) for c in box[:4]])
        for fdi, box in zip(detected_fdi_labels, boxes)
        if int(fdi) in ALL_PERMANENT_FDI
    ]
    perm_fdis = [p[0] for p in perm_pairs]
    perm_boxes = [p[1] for p in perm_pairs]

    resolved_midline_x = (
        float(midline_x)
        if midline_x is not None
        else estimate_dynamic_midline_x(perm_fdis or detected_fdi_labels, perm_boxes or boxes, img_width=img_width)
    )

    if len(perm_boxes) < min_teeth_guard:
        return {
            "verified_missing": [],
            "uncertain_missing": candidate_missing,
            "supernumerary_or_error": supernumerary,
            "midline_x": resolved_midline_x,
            "details": [
                {
                    "status": "UNVERIFIED_INSUFFICIENT_TEETH",
                    "reason": (
                        f"Only {len(perm_boxes)} permanent teeth detected (threshold: {min_teeth_guard}). "
                        "Risk of image truncation or severe occlusion."
                    ),
                }
            ],
        }

    fdi_to_box: Dict[int, List[float]] = {}
    for fdi, box in perm_pairs:
        if fdi not in fdi_to_box:
            fdi_to_box[fdi] = box
        else:
            prev = fdi_to_box[fdi]
            prev_area = max(0.0, float(prev[2]) - float(prev[0])) * max(0.0, float(prev[3]) - float(prev[1]))
            curr_area = max(0.0, float(box[2]) - float(box[0])) * max(0.0, float(box[3]) - float(box[1]))
            if curr_area > prev_area:
                fdi_to_box[fdi] = box
    widths = [max(1.0, float(b[2]) - float(b[0])) for b in perm_boxes]
    avg_tooth_width = float(np.mean(widths)) if widths else 50.0

    verified_missing: List[int] = []
    uncertain_missing: List[int] = []
    details: List[Dict[str, Any]] = []

    for missing_fdi in candidate_missing:
        if missing_fdi in POSTERIOR_DISTAL_TEETH:
            uncertain_missing.append(missing_fdi)
            details.append(
                {
                    "fdi": missing_fdi,
                    "status": "UNCERTAIN_DISTAL_MISSING",
                    "reason": "Outer distal adjacent tooth absent (Posterior region)",
                }
            )
            continue

        pos = missing_fdi % 10
        if pos > 1:
            mesial_fdi = missing_fdi - 1
        else:
            q = missing_fdi // 10
            contralateral_q = {1: 2, 2: 1, 3: 4, 4: 3}.get(q, q)
            mesial_fdi = contralateral_q * 10 + 1

        distal_fdi = missing_fdi + 1 if pos < 8 else None

        left_box = fdi_to_box.get(mesial_fdi)
        right_box = fdi_to_box.get(distal_fdi) if distal_fdi else None

        if left_box is not None and right_box is not None:
            left_center_x = (left_box[0] + left_box[2]) / 2.0
            right_center_x = (right_box[0] + right_box[2]) / 2.0
            gap_distance = abs(right_center_x - left_center_x)

            local_adj_width = (
                (left_box[2] - left_box[0]) + (right_box[2] - right_box[0])
            ) / 2.0
            r_gap = gap_distance / avg_tooth_width if avg_tooth_width > 0 else 0.0
            gap_ratio = gap_distance / local_adj_width if local_adj_width > 0 else 0.0

            if gap_ratio >= gap_ratio_threshold or r_gap > r_gap_threshold:
                verified_missing.append(missing_fdi)
                details.append(
                    {
                        "fdi": missing_fdi,
                        "status": "VERIFIED_MISSING",
                        "r_gap": round(float(r_gap), 3),
                        "gap_ratio": round(float(gap_ratio), 3),
                        "gap_distance": round(float(gap_distance), 1),
                    }
                )
            else:
                uncertain_missing.append(missing_fdi)
                details.append(
                    {
                        "fdi": missing_fdi,
                        "status": "UNCERTAIN_DRIFT_OR_IMPACTION",
                        "r_gap": round(float(r_gap), 3),
                        "gap_ratio": round(float(gap_ratio), 3),
                    }
                )
        else:
            uncertain_missing.append(missing_fdi)
            details.append(
                {
                    "fdi": missing_fdi,
                    "status": "UNCERTAIN_INSUFFICIENT_ADJACENT",
                }
            )

    return {
        "verified_missing": verified_missing,
        "uncertain_missing": uncertain_missing,
        "supernumerary_or_error": supernumerary,
        "midline_x": resolved_midline_x,
        "details": details,
    }


def evaluate_missing_teeth_from_boxes(
    detected_fdi_labels: List[int],
    boxes: List[List[float]],
    img_width: int = 1024,
    img_height: int = 512,
    midline_x: Optional[float] = None,
    min_teeth_guard: int = 8,
    gap_ratio_threshold: float = 1.55,
) -> Dict[str, Any]:
    """
    Evaluates missing and supernumerary teeth using bounding-box spatial gap ratios
    (gap_ratio >= 1.55 across mesial/distal neighbors) and minimum tooth count guard (< 8).
    """
    return verify_missing_teeth(
        detected_fdi_labels=detected_fdi_labels,
        boxes=boxes,
        img_width=img_width,
        img_height=img_height,
        midline_x=midline_x,
        min_teeth_guard=min_teeth_guard,
        r_gap_threshold=gap_ratio_threshold,
        gap_ratio_threshold=gap_ratio_threshold,
    )


def analyze_dentition_from_hitl_doc(
    doc_or_teeth: Union[PanoramaHiTLDocument, Dict[Any, Any], Sequence[Any]],
    implant_fdis: Optional[Sequence[int]] = None,
    img_width: int = 1024,
    img_height: int = 512,
    min_teeth_guard: int = 8,
    gap_ratio_threshold: float = 1.55,
) -> Dict[str, Any]:
    """
    High-level Dental_008 -> Dental_010 dentition analyzer supporting `PanoramaHiTLDocument`,
    legacy `008_tooth_data` dicts, supernumerary isolation (`19/29/39/49` & `is_supernumerary`),
    retained deciduous counterparts (`51..85`), and `Dental_013` implant-replaced tracking.
    """
    teeth: List[ToothAnnotation] = []
    resolved_w, resolved_h = int(img_width), int(img_height)
    preset_midline: Optional[float] = None

    if isinstance(doc_or_teeth, PanoramaHiTLDocument):
        teeth = list(doc_or_teeth.teeth)
        resolved_w = doc_or_teeth.image_meta.width
        resolved_h = doc_or_teeth.image_meta.height
        preset_midline = doc_or_teeth.image_meta.midline_x
    elif isinstance(doc_or_teeth, dict):
        for k, val in doc_or_teeth.items():
            try:
                fdi_val = int(k)
            except (TypeError, ValueError):
                continue
            if isinstance(val, dict) and (val.get("bbox_xyxy") or val.get("bbox")):
                raw_b = val.get("bbox_xyxy") or val.get("bbox")
                teeth.append(
                    ToothAnnotation(
                        fdi=fdi_val,
                        bbox_xyxy=[float(x) for x in raw_b[:4]],
                        confidence=float(val.get("confidence", val.get("conf", 1.0))),
                        is_supernumerary=bool(val.get("is_supernumerary", fdi_val in SUPERNUMERARY_FDI)),
                        restoration_tags=list(val.get("restoration_tags", [])),
                    )
                )
    else:
        for item in doc_or_teeth:
            if isinstance(item, ToothAnnotation):
                teeth.append(item)
            elif isinstance(item, dict) and (item.get("bbox_xyxy") or item.get("bbox")):
                fdi_val = int(item.get("fdi", item.get("toothNumber", 0)))
                raw_b = item.get("bbox_xyxy") or item.get("bbox")
                teeth.append(
                    ToothAnnotation(
                        fdi=fdi_val,
                        bbox_xyxy=[float(x) for x in raw_b[:4]],
                        confidence=float(item.get("confidence", item.get("conf", 1.0))),
                        is_supernumerary=bool(item.get("is_supernumerary", fdi_val in SUPERNUMERARY_FDI)),
                        restoration_tags=list(item.get("restoration_tags", [])),
                    )
                )

    implant_set: Set[int] = set(int(f) for f in (implant_fdis or []))
    for t in teeth:
        if "Implant" in t.restoration_tags and int(t.fdi) in ALL_PERMANENT_FDI:
            implant_set.add(int(t.fdi))

    perm_labels: List[int] = []
    perm_boxes: List[List[float]] = []
    supernumerary_items: List[Dict[str, Any]] = []
    retained_deciduous: List[int] = []

    for t in teeth:
        fdi = int(t.fdi)
        is_super = bool(t.is_supernumerary or fdi in SUPERNUMERARY_FDI)
        if is_super:
            supernumerary_items.append(
                {
                    "instance_id": t.instance_id,
                    "fdi": fdi,
                    "bbox_xyxy": list(t.bbox_xyxy),
                    "confidence": round(float(t.confidence), 4),
                    "quadrant": fdi // 10 if fdi >= 10 else 0,
                }
            )
            continue
        if fdi in DECIDUOUS_FDI:
            retained_deciduous.append(fdi)
            continue
        if fdi in ALL_PERMANENT_FDI:
            perm_labels.append(fdi)
            perm_boxes.append(list(t.bbox_xyxy))

    base_eval = evaluate_missing_teeth_from_boxes(
        detected_fdi_labels=perm_labels,
        boxes=perm_boxes,
        img_width=resolved_w,
        img_height=resolved_h,
        midline_x=preset_midline,
        min_teeth_guard=min_teeth_guard,
        gap_ratio_threshold=gap_ratio_threshold,
    )

    midline_val = float(base_eval["midline_x"])
    perm_widths = [max(1.0, b[2] - b[0]) for b in perm_boxes]
    mean_w = float(np.mean(perm_widths)) if perm_widths else 45.0

    for s_item in supernumerary_items:
        cx = 0.5 * (s_item["bbox_xyxy"][0] + s_item["bbox_xyxy"][2])
        is_mesiodens = abs(cx - midline_val) <= (1.5 * mean_w) and s_item["quadrant"] in (1, 2, 0)
        s_item["subtype"] = "mesiodens" if is_mesiodens else "supernumerary"

    deciduous_counterparts = {
        DECIDUOUS_TO_PERMANENT_MAP[d]: d
        for d in retained_deciduous
        if d in DECIDUOUS_TO_PERMANENT_MAP
    }
    for detail in base_eval.get("details", []):
        fdi_cand = detail.get("fdi")
        if fdi_cand in deciduous_counterparts:
            detail["retained_deciduous_fdi"] = deciduous_counterparts[fdi_cand]

    result = {
        "verified_missing": base_eval["verified_missing"],
        "uncertain_missing": base_eval["uncertain_missing"],
        "implant_replaced_fdi": sorted(implant_set),
        "retained_deciduous_fdi": sorted(set(retained_deciduous)),
        "supernumerary_teeth": supernumerary_items,
        "supernumerary_fdi": sorted(list({int(s["fdi"]) for s in supernumerary_items})),
        "supernumerary_or_error": sorted(list({int(s["fdi"]) for s in supernumerary_items})),
        "midline_x": round(midline_val, 2),
        "details": base_eval["details"],
    }

    if isinstance(doc_or_teeth, PanoramaHiTLDocument):
        doc_or_teeth.missing_fdi = list(result["verified_missing"])
        doc_or_teeth.image_meta.midline_x = result["midline_x"]

    return result


class MissingToothDetector:
    def __init__(self):
        """
        Dental_010: Missing & Supernumerary Teeth Detection Module
        Provides backward-compatible 32-tooth set-difference detection,
        2-stage spatial gap-ratio verification, and Dental_008 PanoramaHiTLDocument integration.
        """
        self.standard_adult_teeth = set(ALL_PERMANENT_FDI)

    def detect(
        self,
        detected_fdi_list: List[int],
        boxes: Optional[List[List[float]]] = None,
        img_width: int = 1024,
        img_height: int = 512,
        midline_x: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        Classifies missing teeth and supernumerary teeth from detected FDI labels
        and optional bounding boxes.
        """
        detected_set = set(int(x) for x in detected_fdi_list)
        missing_teeth = sorted(list(self.standard_adult_teeth - detected_set))
        supernumerary = sorted(list(detected_set - self.standard_adult_teeth - DECIDUOUS_FDI))

        result: Dict[str, Any] = {
            "missing_teeth": missing_teeth,
            "supernumerary_or_error": supernumerary,
        }

        if boxes is not None:
            spatial = verify_missing_teeth(
                detected_fdi_labels=detected_fdi_list,
                boxes=boxes,
                img_width=img_width,
                img_height=img_height,
                midline_x=midline_x,
            )
            result.update(spatial)

        return result

    def detect_from_hitl_doc(
        self,
        doc_or_teeth: Union[PanoramaHiTLDocument, Dict[Any, Any], Sequence[Any]],
        implant_fdis: Optional[Sequence[int]] = None,
    ) -> Dict[str, Any]:
        return analyze_dentition_from_hitl_doc(doc_or_teeth, implant_fdis=implant_fdis)


MissingSupernumeraryDetector = MissingToothDetector
