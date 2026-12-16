# -*- coding: utf-8 -*-
"""NX 지그·치구 반자동 설계 저널 (NX Open Python)

사용법
  1. 제품 파트를 열고, 제품을 지그에 놓일 자세(바닥 = -Z)로 둡니다.
  2. 파일 > 실행 > NX Open (Alt+F8) 에서 이 파일을 선택합니다.
  3. 제품 솔리드 바디를 선택하면 베이스 플레이트, 받침 3개, 로케이터 3개,
     클램프 위치가 별도 바디로 생성되고 BOM CSV가 파트 옆에 저장됩니다.
  4. 결과가 마음에 안 들면 Ctrl+Z 한 번으로 전부 되돌릴 수 있습니다.

파라미터는 ../config/jig_config.json 에서 바꿉니다 (없으면 기본값).
"""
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

from jig_designer import load_config, compute_layout, write_bom_csv  # noqa: E402

CONFIG_PATH = os.path.join(ROOT, "config", "jig_config.json")

# UF_solid_type = 70, UF_solid_body_subtype = 0
SOLID_TYPE = 70
SOLID_BODY_SUBTYPE = 0


def main():
    session = NXOpen.Session.GetSession()
    uf = NXOpen.UF.UFSession.GetUFSession()
    ui = NXOpen.UI.GetUI()
    work = session.Parts.Work
    lw = session.ListingWindow
    lw.Open()

    if work is None:
        ui.NXMessageBox.Show("Jig Designer", NXOpen.NXMessageBox.DialogType.Error,
                             "열린 파트가 없습니다.")
        return

    body = select_body(ui)
    if body is None:
        return

    cfg = load_config(CONFIG_PATH if os.path.exists(CONFIG_PATH) else None)
    bbox = ask_bbox(uf, body.Tag)  # 절대좌표 축정렬 [xmin,ymin,zmin,xmax,ymax,zmax]
    layout = compute_layout(bbox, cfg)

    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Jig Designer")
    created = []
    for el in layout.elements:
        try:
            feat = make_block(work, el) if el.kind == "block" else make_cylinder(work, el)
            bodies = feat.GetBodies()
            for b in bodies:
                b.SetName(el.name)
            feat.SetName(el.name)
            created.append((el, bodies))
        except Exception as ex:  # 하나 실패해도 나머지는 계속
            lw.WriteLine("[실패] {}: {}".format(el.name, ex))

    style(session, work, cfg, created)
    session.UpdateManager.DoUpdate(mark)

    bom_path = bom_output_path(work)
    try:
        write_bom_csv(layout, bom_path)
        bom_msg = "BOM 저장: " + bom_path
    except Exception as ex:
        bom_msg = "BOM 저장 실패: {}".format(ex)

    lw.WriteLine("=== Jig Designer ===")
    lw.WriteLine("제품 크기: {:.1f} x {:.1f} x {:.1f}".format(
        bbox[3] - bbox[0], bbox[4] - bbox[1], bbox[5] - bbox[2]))
    lw.WriteLine("생성 요소: {}/{}".format(len(created), len(layout.elements)))
    for el, _ in created:
        lw.WriteLine("  {:<16} {:<18} {}".format(el.name, el.spec(), el.note))
    for w in layout.warnings:
        lw.WriteLine("[주의] " + w)
    lw.WriteLine(bom_msg)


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
        "지그를 만들 제품 솔리드 바디를 선택하세요", "Jig Designer",
        NXOpen.Selection.SelectionScope.AnyInAssembly,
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


def make_cylinder(work, el):
    c = work.Features.CreateCylinderBuilder(NXOpen.Features.Feature.Null)
    try:
        c.BooleanOption.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Create
        c.Type = NXOpen.Features.CylinderBuilder.Types.AxisDiameterAndHeight
        c.Diameter.RightHandSide = fmt(el.diameter)
        c.Height.RightHandSide = fmt(el.height)
        origin = NXOpen.Point3d(*el.origin)
        upd = NXOpen.SmartObject.UpdateOption.WithinModeling
        direction = work.Directions.CreateDirection(origin, NXOpen.Vector3d(0.0, 0.0, 1.0), upd)
        point = work.Points.CreatePoint(origin)
        c.Axis.Direction = direction
        c.Axis.Point = point
        return c.CommitFeature()
    finally:
        c.Destroy()


def style(session, work, cfg, created):
    colors = cfg.get("colors", {})
    all_bodies = []
    for el, bodies in created:
        all_bodies.extend(bodies)
        color = colors.get(el.role)
        if color is None:
            continue
        dm = session.DisplayManager.NewDisplayModification()
        try:
            dm.ApplyToAllFaces = True
            dm.NewColor = int(color)
            dm.Apply(bodies)
        finally:
            dm.Dispose()
    layer = cfg.get("layer")
    if layer and all_bodies:
        try:
            work.Layers.MoveDisplayableObjects(int(layer), all_bodies)
        except Exception:
            pass


def bom_output_path(work):
    full = work.FullPath
    folder = os.path.dirname(full) if full else os.path.expanduser("~")
    base = os.path.splitext(os.path.basename(full))[0] if full else "jig"
    return os.path.join(folder, base + "_JIG_BOM.csv")


def fmt(v):
    return "{:.4f}".format(float(v)).rstrip("0").rstrip(".")


def GetUnloadOption(dummy):
    return int(NXOpen.Session.LibraryUnloadOption.Immediately)


if __name__ == "__main__":
    main()
