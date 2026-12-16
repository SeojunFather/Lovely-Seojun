# -*- coding: utf-8 -*-
"""NX 안착(포켓) 지그 반자동 설계 저널 (NX Open Python, NX 1980 기준)

사용법
  1. 제품 바디가 들어 있는 파트를 작업 파트로 엽니다.
     (어셈블리라면 제품을 WAVE 링크로 작업 파트에 가져온 뒤 실행)
  2. 제품을 지그에 놓일 자세(바닥 = -Z)로 둡니다.
  3. Alt+F8 에서 이 파일을 실행하고 제품 솔리드 바디를 선택합니다.
  4. 결과:
     - NEST_PLATE: 제품 형상대로 파낸 포켓 + 공차 오프셋
     - 손가락 홈 2곳, 코너 릴리프 4곳, M6 카운터보어 고정 구멍 4곳
     - <파트명>_NEST_BOM.csv
  5. Ctrl+Z 한 번으로 전부 되돌릴 수 있습니다.

파라미터: ../config/nest_config.json (지그 유형 preset, 공차, 깊이 등)
"""
import json
import os
import sys

import NXOpen
import NXOpen.Features
import NXOpen.GeometricUtilities
import NXOpen.UF

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from jig_designer.nest import nest_config, compute_nest_layout, nest_bom_rows  # noqa: E402
from jig_designer.bom import HEADER  # noqa: E402

CONFIG_PATH = os.path.join(ROOT, "config", "nest_config.json")
SOLID_TYPE = 70
SOLID_BODY_SUBTYPE = 0
PLATE_COLOR = 130
LAYER = 50


def main():
    session = NXOpen.Session.GetSession()
    uf = NXOpen.UF.UFSession.GetUFSession()
    ui = NXOpen.UI.GetUI()
    work = session.Parts.Work
    lw = session.ListingWindow
    lw.Open()

    if work is None:
        ui.NXMessageBox.Show("Nest Jig", NXOpen.NXMessageBox.DialogType.Error, "열린 파트가 없습니다.")
        return

    product = select_body(ui)
    if product is None:
        return

    user = None
    if os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user = json.load(f)
    cfg = nest_config(user)

    bbox = ask_bbox(uf, product.Tag)
    layout = compute_nest_layout(bbox, cfg)
    log = []

    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Nest Jig")

    # 1) 플레이트
    plate_el = layout.by_role("plate")[0]
    plate_feat = make_block(work, plate_el)
    plate = plate_feat.GetBodies()[0]
    plate.SetName(plate_el.name)
    plate_feat.SetName(plate_el.name)

    # 2) 제품 형상 빼기 (제품은 남김)
    try:
        bool_feat = subtract_keep_tool(work, plate, product)
        bool_feat.SetName("POCKET")
        log.append("포켓: 제품 형상으로 파냄")
    except Exception as ex:
        log.append("[실패] 포켓 파기: {}".format(ex))
        bool_feat = None

    # 3) 포켓 면을 공차만큼 넓히기
    if bool_feat is not None and cfg["clearance"] > 0:
        try:
            faces = pocket_faces(bool_feat, plate_el.bounds()[5])
            if faces:
                off = offset_faces(work, faces, -cfg["clearance"])
                off.SetName("POCKET_CLEARANCE")
                log.append("포켓 공차: {:g}mm ({}면)".format(cfg["clearance"], len(faces)))
            else:
                log.append("[주의] 오프셋할 포켓 면을 찾지 못했습니다. 공차 없이 남았습니다.")
        except Exception as ex:
            log.append("[주의] 포켓 공차 오프셋 실패 (공차 없이 남음): {}".format(ex))

    # 4) 손가락 홈, 코너 릴리프, 볼트 구멍 빼기
    for el in layout.elements:
        if el.op != "subtract" or el.kind != "cylinder":
            continue
        try:
            f = make_cylinder(work, el, target=plate)
            f.SetName(el.name)
        except Exception as ex:
            log.append("[실패] {}: {}".format(el.name, ex))

    paint(session, work, plate)
    session.UpdateManager.DoUpdate(mark)

    bom_path = output_path(work, "_NEST_BOM.csv")
    try:
        write_rows(bom_path, nest_bom_rows(layout, cfg))
        log.append("BOM 저장: " + bom_path)
    except Exception as ex:
        log.append("BOM 저장 실패: {}".format(ex))

    lw.WriteLine("=== Nest Jig: {} ===".format(cfg["label"]))
    lw.WriteLine("제품 크기: {:.2f} x {:.2f} x {:.2f}".format(
        bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2]))
    lw.WriteLine("플레이트: {}  재질: {}".format(plate_el.spec(), cfg["material"]))
    for line in log:
        lw.WriteLine(line)
    for w in layout.warnings:
        lw.WriteLine("[주의] " + w)


def ask_bbox(uf, tag):
    """절대좌표 축정렬 바운딩박스 [xmin,ymin,zmin,xmax,ymax,zmax].
    NX Python 에서는 UF_MODL_ask_bounding_box 가 uf.ModlGeneral 아래에 있습니다."""
    for holder in ("ModlGeneral", "Modl"):
        obj = getattr(uf, holder, None)
        if obj is not None and hasattr(obj, "AskBoundingBox"):
            return list(obj.AskBoundingBox(tag))
    raise RuntimeError("AskBoundingBox 를 찾을 수 없습니다.")


def select_body(ui):
    mask = NXOpen.Selection.MaskTriple(SOLID_TYPE, SOLID_BODY_SUBTYPE, 0)
    resp, obj, _ = ui.SelectionManager.SelectTaggedObject(
        "포켓을 만들 제품 솔리드 바디를 선택하세요 (작업 파트 안)", "Nest Jig",
        NXOpen.Selection.SelectionScope.WorkPart,
        NXOpen.Selection.SelectionAction.ClearAndEnableSpecific,
        False, False, [mask])
    ok = (NXOpen.Selection.Response.Ok, NXOpen.Selection.Response.ObjectSelected,
          NXOpen.Selection.Response.ObjectSelectedByName)
    if resp not in ok or obj is None:
        return None
    return obj


def make_block(work, el):
    b = work.Features.CreateBlockFeatureBuilder(NXOpen.Features.Feature.Null)
    try:
        b.BooleanOption.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Create
        b.Type = NXOpen.Features.BlockFeatureBuilder.Types.OriginAndEdgeLengths
        dx, dy, dz = el.size
        b.SetOriginAndLengths(NXOpen.Point3d(*el.origin), fmt(dx), fmt(dy), fmt(dz))
        return b.CommitFeature()
    finally:
        b.Destroy()


def make_cylinder(work, el, target=None):
    c = work.Features.CreateCylinderBuilder(NXOpen.Features.Feature.Null)
    try:
        if target is None:
            c.BooleanOption.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Create
        else:
            c.BooleanOption.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Subtract
            c.BooleanOption.SetTargetBodies([target])
        c.Type = NXOpen.Features.CylinderBuilder.Types.AxisDiameterAndHeight
        c.Diameter.RightHandSide = fmt(el.diameter)
        c.Height.RightHandSide = fmt(el.height)
        origin = NXOpen.Point3d(*el.origin)
        upd = NXOpen.SmartObject.UpdateOption.WithinModeling
        c.Axis.Direction = work.Directions.CreateDirection(origin, NXOpen.Vector3d(0.0, 0.0, 1.0), upd)
        c.Axis.Point = work.Points.CreatePoint(origin)
        return c.CommitFeature()
    finally:
        c.Destroy()


def body_rule(work, bodies):
    try:
        return work.ScRuleFactory.CreateRuleBodyDumb(bodies, True)
    except TypeError:  # 버전에 따라 인자 1개
        return work.ScRuleFactory.CreateRuleBodyDumb(bodies)


def subtract_keep_tool(work, target, tool):
    b = work.Features.CreateBooleanBuilderUsingCollector(NXOpen.Features.BooleanFeature.Null)
    try:
        b.Operation = NXOpen.Features.Feature.BooleanType.Subtract
        try:
            b.Targets.Add(target)
        except AttributeError:
            b.Target = target
        coll = work.ScCollectors.CreateCollector()
        coll.ReplaceRules([body_rule(work, [tool])], False)
        b.ToolBodyCollector = coll
        b.RetainTool = True
        return b.CommitFeature()
    finally:
        b.Destroy()


def pocket_faces(bool_feat, plate_top_z):
    """Boolean 이 만든 면 중 플레이트 윗면을 뺀 나머지 = 포켓 면."""
    out = []
    for face in bool_feat.GetFaces():
        if is_top_face(face, plate_top_z):
            continue
        out.append(face)
    return out


def is_top_face(face, z, tol=1e-3):
    """플레이트 윗면(높이 z 의 수평 평면)인지 확인."""
    try:
        if face.SolidFaceType != NXOpen.Face.FaceType.Planar:
            return False
        b = ask_bbox(NXOpen.UF.UFSession.GetUFSession(), face.Tag)
        return abs(b[2] - z) < tol and abs(b[5] - z) < tol
    except Exception:
        return False


def offset_faces(work, faces, distance):
    """포켓 면의 법선은 빈 공간 쪽이므로 음수 거리 = 포켓이 커짐."""
    b = work.Features.CreateOffsetFaceBuilder(NXOpen.Features.Feature.Null)
    try:
        b.Distance.RightHandSide = fmt(distance)
        rule = work.ScRuleFactory.CreateRuleFaceDumb(faces)
        b.FaceCollector.ReplaceRules([rule], False)
        return b.CommitFeature()
    finally:
        b.Destroy()


def paint(session, work, body):
    dm = session.DisplayManager.NewDisplayModification()
    try:
        dm.ApplyToAllFaces = True
        dm.NewColor = PLATE_COLOR
        dm.Apply([body])
    finally:
        dm.Dispose()
    try:
        work.Layers.MoveDisplayableObjects(LAYER, [body])
    except Exception:
        pass


def write_rows(path, rows):
    import csv
    import io
    with io.open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(rows)


def output_path(work, suffix):
    full = work.FullPath
    folder = os.path.dirname(full) if full else os.path.expanduser("~")
    base = os.path.splitext(os.path.basename(full))[0] if full else "jig"
    return os.path.join(folder, base + suffix)


def fmt(v):
    s = "{:.4f}".format(float(v)).rstrip("0").rstrip(".")
    return s if s not in ("", "-0") else "0"


def GetUnloadOption(dummy):
    return int(NXOpen.Session.LibraryUnloadOption.Immediately)


if __name__ == "__main__":
    main()
