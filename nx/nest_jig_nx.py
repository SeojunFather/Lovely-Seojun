# -*- coding: utf-8 -*-
"""NX 안착 지그 반자동 설계 저널 (NX Open Python, NX 1980 기준) v0.6

실행: 도구 탭 > 저널 > 재생 → 이 파일 → 실행
  1) 제품 솔리드 바디 선택 (작업 파트 안)
  2) 안착 방향 정하기
       - 바닥에 닿을 평면을 클릭  → 그 면이 지그 바닥 쪽
       - 취소(건너뛰기)           → 지금 화면 방향 사용, 질문 창에서
                                    예 = 화면 아래쪽이 바닥 (정면/측면 뷰)
                                    아니오 = 화면 안쪽이 바닥 (위에서 본 뷰)
  3) 결과
       guide 모드(기본): 평판 + 가이드 블록 6개 + 볼트/다웰 구멍 (포켓 가공 없음)
       rect  모드      : 2.5D 사각 포켓 + 도그본 릴리프 + 손가락 홈
       exact 모드      : 제품 형상 그대로 빼기 (비권장)
       <파트명>_NEST_BOM.csv, <파트명>_NEST_DFM.txt (가공성 검토)
  Ctrl+Z 한 번으로 전부 되돌릴 수 있습니다.

파라미터: ../config/nest_config.json
"""
import csv
import io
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

# NX 세션 안에서 모듈이 캐시되므로 수정본을 다시 읽도록 지움
for _m in [m for m in list(sys.modules) if m == "jig_designer" or m.startswith("jig_designer.")]:
    del sys.modules[_m]

from jig_designer.nest import (nest_config, compute_nest_layout, nest_bom_rows, dfm_lines,  # noqa: E402
                               _merge_boxes)
from jig_designer.bom import HEADER  # noqa: E402
from jig_designer.fasteners import NX_SCREW_STANDARD  # noqa: E402
from jig_designer.frame import Frame, local_bbox  # noqa: E402

CONFIG_PATH = os.path.join(ROOT, "config", "nest_config.json")
SOLID_TYPE = 70
SOLID_BODY_SUBTYPE = 0
SOLID_FACE_SUBTYPE = 2
COLORS = {"plate": 130, "guide": 36}
LAYER = 50


def main():
    del NX_HOLE_LOG[:]
    session = NXOpen.Session.GetSession()
    uf = NXOpen.UF.UFSession.GetUFSession()
    ui = NXOpen.UI.GetUI()
    work = session.Parts.Work
    lw = session.ListingWindow
    lw.Open()
    if work is None:
        ui.NXMessageBox.Show("Nest Jig", NXOpen.NXMessageBox.DialogType.Error, "열린 파트가 없습니다.")
        return

    product = select_object(ui, "지그를 만들 제품 솔리드 바디를 선택하세요 (작업 파트 안)",
                            SOLID_TYPE, SOLID_BODY_SUBTYPE)
    if product is None:
        return

    face = select_object(ui, "바닥에 닿을 평면을 선택하세요. 건너뛰면(취소) 현재 화면 방향을 씁니다.",
                         SOLID_TYPE, SOLID_FACE_SUBTYPE)
    log = []
    frame, how = make_frame(uf, work, product, face, log)

    user = None
    if os.path.exists(CONFIG_PATH):
        with io.open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user = json.load(f)
    cfg = nest_config(user)

    bbox = product_bbox(uf, work, product, frame, log)
    res = compute_nest_layout(bbox, cfg)
    if res.info["mode"] == "rect":
        # 제품 단면으로 실제 윤곽·바닥 접촉 패드를 읽어 포켓·자석 위치를 다시 계산
        try:
            sections, bottom = product_sections(session, uf, work, product, frame, bbox[2],
                                                res.info["depth"], log)
            res = compute_nest_layout(bbox, cfg, sections, bottom)
        except Exception as ex:
            log.append("[주의] 제품 단면 읽기 실패 → 바운딩박스 사각 포켓: {}".format(ex))

    mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Nest Jig")

    plate_el = res.by_role("plate")[0]
    plate_feat = make_block(work, plate_el, frame)
    plate = plate_feat.GetBodies()[0]
    plate.SetName(plate_el.name)
    plate_feat.SetName(plate_el.name)
    style(session, work, [plate], COLORS["plate"])

    if cfg["pocket_mode"] == "exact":
        exact_pocket(work, plate, product, plate_el, cfg, log)

    guide_bodies = []
    guides_by_name = {}
    # 가이드 블록을 먼저 만들어야 가이드 쪽 나사 구멍을 뚫을 수 있음
    ordered = [e for e in res.elements if e.op == "add"] + [e for e in res.elements if e.op != "add"]
    for el in ordered:
        if el.role == "plate" or (cfg["pocket_mode"] == "exact" and el.role == "pocket"):
            continue
        try:
            target = plate if el.op == "subtract" else None
            if getattr(el, "hole", None):
                make_hole_any(work, el, frame, plate, guides_by_name, log)
                continue
            if el.kind == "block":
                feat = make_block(work, el, frame, target)
            else:
                feat = make_cylinder(work, el, frame, target)
            feat.SetName(el.name)
            if el.op == "add":
                for b in feat.GetBodies():
                    b.SetName(el.name)
                    guide_bodies.append((el, b))
                    guides_by_name[el.name] = b
        except Exception as ex:
            log.append("[실패] {}: {}".format(el.name, ex))
    style(session, work, [b for _, b in guide_bodies], COLORS["guide"])

    # 가이드 ↔ 제품 실제 간격 측정 (바운딩박스 위치에 제품 면이 없는지 확인)
    if guide_bodies:
        measure_guides(work, product, guide_bodies, cfg["clearance"], log)
    dump_hole_api(work)
    if cfg.get("edge_chamfer") or (cfg.get("chamfer") and res.info["mode"] == "rect"):
        chamfer_plate(work, plate, plate_el, frame, res, cfg, log)

    session.UpdateManager.DoUpdate(mark)

    bom_path = output_path(work, "_NEST_BOM.csv")
    dfm_path = output_path(work, "_NEST_DFM.txt")
    last_path = os.path.join(ROOT, "output", "last_run.txt")
    nx_holes = ["NX 구멍 {}: {}".format(n, t) for n, t in NX_HOLE_LOG]
    report = header_lines(res, cfg, how) + log + ["[주의] " + w for w in res.warnings] + [""] + \
        ["=== NX 구멍 시리즈 값 ==="] + nx_holes + [""] + \
        ["=== CNC 가공성 검토 ==="] + dfm_lines(res)
    try:
        write_rows(bom_path, nest_bom_rows(res, cfg))
        with io.open(dfm_path, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(report) + "\n")
        if not os.path.isdir(os.path.dirname(last_path)):
            os.makedirs(os.path.dirname(last_path))
        with io.open(last_path, "w", encoding="utf-8-sig") as f:
            f.write("\n".join(report) + "\n")
        report.append("BOM: " + bom_path)
        report.append("가공성 검토: " + dfm_path)
    except Exception as ex:
        report.append("파일 저장 실패: {}".format(ex))
    for line in report:
        lw.WriteLine(line)


# ---------------------------------------------------------------- 선택 / 방향

def select_object(ui, message, typ, subtype):
    mask = NXOpen.Selection.MaskTriple(typ, subtype, 0)
    resp, obj, _ = ui.SelectionManager.SelectTaggedObject(
        message, "Nest Jig", NXOpen.Selection.SelectionScope.WorkPart,
        NXOpen.Selection.SelectionAction.ClearAndEnableSpecific, False, False, [mask])
    ok = (NXOpen.Selection.Response.Ok, NXOpen.Selection.Response.ObjectSelected,
          NXOpen.Selection.Response.ObjectSelectedByName)
    if resp not in ok or obj is None:
        return None
    return obj


def make_frame(uf, work, product, face, log):
    if face is not None:
        try:
            n = face_normal(uf, face, product)
            frame = Frame.from_bottom_normal(n, hint_x=longest_edge_dir(face))
            return frame, "선택한 바닥면 기준"
        except Exception as ex:
            log.append("[주의] 바닥면 법선 계산 실패 → 화면 방향 사용: {}".format(ex))
    m = work.ModelingViews.WorkView.Matrix
    xv = (m.Xx, m.Xy, m.Xz)   # 화면 오른쪽 = 지그 X
    yv = (m.Yx, m.Yy, m.Yz)   # 화면 위쪽
    zv = (m.Zx, m.Zy, m.Zz)   # 화면에서 사용자 쪽
    ui = NXOpen.UI.GetUI()
    ans = ui.NXMessageBox.Show(
        "Nest Jig 안착 방향", NXOpen.NXMessageBox.DialogType.Question,
        "지금 화면을 옆에서 본 모습으로 볼까요?\n\n"
        "예: 화면 아래쪽이 바닥 (정면/측면 뷰에서 실행할 때)\n"
        "아니오: 화면 안쪽이 바닥 (위에서 내려다본 뷰에서 실행할 때)")
    if ans == 1:
        frame = Frame.from_bottom_normal(tuple(-c for c in yv), hint_x=xv)
        return frame, "현재 화면 기준 (화면 아래쪽 = 바닥)"
    frame = Frame.from_bottom_normal(tuple(-c for c in zv), hint_x=xv)
    return frame, "현재 화면 기준 (화면 안쪽 = 바닥)"


def face_normal(uf, face, body):
    if face.SolidFaceType != NXOpen.Face.FaceType.Planar:
        raise ValueError("평면이 아닙니다.")
    data = uf.Modeling.AskFaceData(face.Tag)
    vecs = [v for v in data if isinstance(v, (list, tuple)) and len(v) == 3]
    point, direction = vecs[0], vecs[1]
    # 몸체 중심에서 면 쪽을 향하도록 부호 결정 (바깥 법선)
    b = ask_bbox(uf, body.Tag)
    center = ((b[0] + b[3]) / 2.0, (b[1] + b[4]) / 2.0, (b[2] + b[5]) / 2.0)
    to_face = [point[i] - center[i] for i in range(3)]
    if sum(direction[i] * to_face[i] for i in range(3)) < 0:
        direction = [-c for c in direction]
    return tuple(direction)


def longest_edge_dir(face):
    best, vec = 0.0, None
    for e in face.GetEdges():
        try:
            p1, p2 = e.GetVertices()
        except Exception:
            continue
        d = (p2.X - p1.X, p2.Y - p1.Y, p2.Z - p1.Z)
        L = sum(c * c for c in d)
        if L > best:
            best, vec = L, d
    return vec


def product_sections(session, uf, work, body, frame, zmin, depth, log):
    """지그 좌표 높이별 제품 단면 → [(바닥에서 높이, [(x0, x1, y0, y1) 영역들])]"""
    hs = [0.05]
    h = 0.5
    while h < depth + 1e-6:
        hs.append(round(h, 3))
        h += 0.5
    if hs[-1] < depth - 0.05:
        hs.append(round(depth - 0.05, 3))
    out = []
    bottom = []
    for dz in hs:
        zc = zmin + dz
        org = tuple(c * zc for c in frame.z)
        plane = work.Planes.CreatePlane(NXOpen.Point3d(*org), NXOpen.Vector3d(*frame.z),
                                        NXOpen.SmartObject.UpdateOption.WithinModeling)
        b = work.Features.CreateSectionCurveBuilder(NXOpen.Features.Feature.Null)
        try:
            b.ObjectsToSection.Add(body)
            b.SectionPlanes.Add(plane)
            b.Associative = False
            b.Commit()
            objs = list(b.GetCommittedObjects())
        finally:
            b.Destroy()
        boxes = []
        if dz == hs[0]:
            # 바닥 접촉면 윤곽 선분 (호는 현으로 이어 붙임)
            for o in objs:
                if type(o).__name__ == "Line":
                    a = frame.to_local((o.StartPoint.X, o.StartPoint.Y, o.StartPoint.Z))
                    c = frame.to_local((o.EndPoint.X, o.EndPoint.Y, o.EndPoint.Z))
                    bottom.append(((a[0], a[1]), (c[0], c[1])))
        for o in objs:
            try:
                bb = ask_bbox(uf, o.Tag)
                pts = [frame.to_local((x, y, z)) for x in (bb[0], bb[3]) for y in (bb[1], bb[4])
                       for z in (bb[2], bb[5])]
                boxes.append((min(p[0] for p in pts), max(p[0] for p in pts),
                              min(p[1] for p in pts), max(p[1] for p in pts)))
            except Exception:
                pass
        comps = _merge_boxes(boxes, 0.01)
        out.append((dz, comps))
        session.UpdateManager.AddObjectsToDeleteList(objs + [plane])
        session.UpdateManager.DoUpdate(session.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "section"))
    log.append("제품 단면 {}개 높이 (0.05 ~ {:.2f}mm) 읽음, 바닥 영역 {}곳".format(
        len(out), hs[-1], len(out[0][1]) if out else 0))
    return out, bottom


def ask_bbox(uf, tag):
    """절대좌표 축정렬 [xmin,ymin,zmin,xmax,ymax,zmax] (NX Python: uf.ModlGeneral)."""
    for holder in ("ModlGeneral", "Modl"):
        obj = getattr(uf, holder, None)
        if obj is not None and hasattr(obj, "AskBoundingBox"):
            return list(obj.AskBoundingBox(tag))
    raise RuntimeError("AskBoundingBox 를 찾을 수 없습니다.")


def product_bbox(uf, work, body, frame, log):
    if frame.is_absolute():
        return ask_bbox(uf, body.Tag)
    try:
        m = NXOpen.Matrix3x3()
        m.Xx, m.Xy, m.Xz = frame.x
        m.Yx, m.Yy, m.Yz = frame.y
        m.Zx, m.Zy, m.Zz = frame.z
        nxm = work.NXMatrices.Create(m)
        csys = work.CoordinateSystems.CreateCoordinateSystem(NXOpen.Point3d(0.0, 0.0, 0.0), nxm, False)
        out = uf.ModlGeneral.AskBoundingBoxExact(body.Tag, csys.Tag)
        corner, dist = out[0], out[2]
        lo = frame.to_local(tuple(corner))
        return [lo[0], lo[1], lo[2], lo[0] + dist[0], lo[1] + dist[1], lo[2] + dist[2]]
    except Exception as ex:
        log.append("[주의] 정밀 바운딩박스 실패, 꼭짓점 기준으로 계산: {}".format(ex))
    pts = []
    for e in body.GetEdges():
        try:
            p1, p2 = e.GetVertices()
            pts += [(p1.X, p1.Y, p1.Z), (p2.X, p2.Y, p2.Z)]
        except Exception:
            pass
    return list(local_bbox(pts, frame))


# ---------------------------------------------------------------- 피처 생성

def make_block(work, el, frame, target=None):
    """블록 생성. 빼기는 블록 빌더의 BooleanOption 이 NX 1980 저널에서 무시되어
    (별도 바디로 남음) 새 바디로 만든 뒤 부울 빼기 기능으로 뺀다."""
    b = work.Features.CreateBlockFeatureBuilder(NXOpen.Features.Feature.Null)
    try:
        b.BooleanOption.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Create
        b.Type = NXOpen.Features.BlockFeatureBuilder.Types.OriginAndEdgeLengths
        if not frame.is_absolute():
            b.SetOrientation(NXOpen.Vector3d(*frame.x), NXOpen.Vector3d(*frame.y))
        dx, dy, dz = el.size
        b.SetOriginAndLengths(NXOpen.Point3d(*frame.to_abs(el.origin)), fmt(dx), fmt(dy), fmt(dz))
        feat = b.CommitFeature()
    finally:
        b.Destroy()
    if target is None:
        return feat
    feat.SetName(el.name)
    return subtract_bodies(work, target, feat.GetBodies())


def subtract_bodies(work, target, tools, retain=False):
    bb = work.Features.CreateBooleanBuilderUsingCollector(NXOpen.Features.BooleanFeature.Null)
    try:
        bb.Operation = NXOpen.Features.Feature.BooleanType.Subtract
        try:
            bb.Targets.Add(target)
        except AttributeError:
            bb.Target = target
        coll = work.ScCollectors.CreateCollector()
        try:
            rule = work.ScRuleFactory.CreateRuleBodyDumb(list(tools), True)
        except TypeError:
            rule = work.ScRuleFactory.CreateRuleBodyDumb(list(tools))
        coll.ReplaceRules([rule], False)
        bb.ToolBodyCollector = coll
        bb.RetainTool = retain
        return bb.CommitFeature()
    finally:
        bb.Destroy()


def make_cylinder(work, el, frame, target=None):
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
        origin = NXOpen.Point3d(*frame.to_abs(el.origin))
        upd = NXOpen.SmartObject.UpdateOption.WithinModeling
        c.Axis.Direction = work.Directions.CreateDirection(origin, NXOpen.Vector3d(*frame.z), upd)
        c.Axis.Point = work.Points.CreatePoint(origin)
        return c.CommitFeature()
    finally:
        c.Destroy()


def exact_pocket(work, plate, product, plate_el, cfg, log):
    """비권장 모드: 제품 형상 그대로 빼기 + 공차 오프셋."""
    try:
        b = work.Features.CreateBooleanBuilderUsingCollector(NXOpen.Features.BooleanFeature.Null)
        try:
            b.Operation = NXOpen.Features.Feature.BooleanType.Subtract
            try:
                b.Targets.Add(plate)
            except AttributeError:
                b.Target = plate
            coll = work.ScCollectors.CreateCollector()
            try:
                rule = work.ScRuleFactory.CreateRuleBodyDumb([product], True)
            except TypeError:
                rule = work.ScRuleFactory.CreateRuleBodyDumb([product])
            coll.ReplaceRules([rule], False)
            b.ToolBodyCollector = coll
            b.RetainTool = True
            feat = b.CommitFeature()
        finally:
            b.Destroy()
        faces = list(feat.GetFaces())
        if faces and cfg["clearance"] > 0:
            o = work.Features.CreateOffsetFaceBuilder(NXOpen.Features.Feature.Null)
            try:
                o.Distance.RightHandSide = fmt(-cfg["clearance"])
                o.FaceCollector.ReplaceRules([work.ScRuleFactory.CreateRuleFaceDumb(faces)], False)
                o.CommitFeature()
            finally:
                o.Destroy()
        log.append("exact 포켓: 제품 형상 빼기 ({}면)".format(len(faces)))
    except Exception as ex:
        log.append("[실패] exact 포켓: {}".format(ex))


def measure_guides(work, product, guide_bodies, clearance, log):
    try:
        unit = work.UnitCollection.FindObject("MilliMeter")
    except Exception:
        unit = None
    bad = 0
    for el, body in guide_bodies:
        try:
            md = work.MeasureManager.NewDistance(
                unit, NXOpen.MeasureManager.MeasureType.Minimum, body, product)
            gap = md.Value
        except Exception as ex:
            log.append("[주의] {} 간격 측정 실패: {}".format(el.name, ex))
            continue
        if gap < clearance - 0.005:
            log.append("[NG] {}: 제품과 간섭 (간격 {:.3f}mm)".format(el.name, gap))
            bad += 1
        elif gap > clearance + 0.3:
            log.append("[주의] {}: 실제 간격 {:.3f}mm (목표 {:g}) → 이 위치에 제품 면이 없을 수 있음, "
                       "가이드를 옮기세요".format(el.name, gap, clearance))
            bad += 1
        else:
            log.append("[OK] {}: 실제 간격 {:.3f}mm".format(el.name, gap))
    if not bad:
        log.append("가이드가 모두 목표 공차로 제품 면에 맞닿습니다.")


# ---------------------------------------------------------------- 구멍 기능 (Hole)

HB = None


def _hb():
    global HB
    if HB is None:
        HB = NXOpen.Features.HolePackageBuilder
    return HB


def _expr(b, names, value):
    for n in names:
        e = getattr(b, n, None)
        if e is not None and hasattr(e, "RightHandSide"):
            e.RightHandSide = fmt(value)
            return n
    raise AttributeError("식 속성 없음: " + "/".join(names))


def _enum(b, prop, enum_cls, names):
    E = getattr(_hb(), enum_cls)
    for n in names:
        if hasattr(E, n):
            setattr(b, prop, getattr(E, n))
            return n
    raise AttributeError("{}.{} 값 없음: {}".format(enum_cls, prop, "/".join(names)))


def make_hole_any(work, el, frame, plate, guides, log):
    """구멍 기능으로 만들고, 실패하면 원통 빼기로 대신 만든 뒤 사유를 기록."""
    h = el.hole
    try:
        if h["kind"] == "series":
            # 플레이트: 바닥에서 카운터보어 간격 구멍 (관통)
            hole_feature(work, frame, plate, h["start"], h["direction"], "counterbore",
                         diameter=h["diameter"], cbore_d=h["cbore_d"], cbore_depth=h["cbore_depth"],
                         through=True, name=el.name + "_PLATE", screw=h.get("screw"))
            # 가이드: 바닥면에서 나사 구멍
            gb = guides.get(h.get("end_body"))
            if gb is not None:
                top = h["start"][2] + h["plate_t"]
                try:
                    hole_feature(work, frame, gb, (h["start"][0], h["start"][1], top), h["direction"],
                                 "threaded", thread=h["thread"], thread_depth=h["thread_depth"],
                                 depth=h["thread_depth"] + 1.0, tap_drill=h["tap_drill"],
                                 name=el.name + "_TAP")
                except Exception as ex:
                    # 플레이트 쪽은 이미 구멍 기능으로 뚫림: 가이드 탭만 수동 작업으로 남김
                    log.append("[주의] {}: 가이드 탭 {} 구멍 기능 실패 ({}) → 가이드에 수동으로 탭 구멍 추가 필요".format(
                        el.name, h["thread"], ex))
        elif h["kind"] == "simple" and h.get("end_body"):
            hole_feature(work, frame, plate, h["start"], h["direction"], "simple",
                         diameter=h["diameter"], through=True, name=el.name + "_PLATE")
            gb = guides.get(h.get("end_body"))
            if gb is not None:
                top = h["start"][2] + h["plate_t"]
                hole_feature(work, frame, gb, (h["start"][0], h["start"][1], top), h["direction"],
                             "simple", diameter=h["diameter"], through=False,
                             depth=h["depth"] - h["plate_t"], name=el.name + "_GUIDE")
        else:
            hole_feature(work, frame, plate, h["start"], h["direction"], h["kind"],
                         diameter=h["diameter"], cbore_d=h.get("cbore_d"),
                         cbore_depth=h.get("cbore_depth"), through=h["through"],
                         depth=h.get("depth"), name=el.name, screw=h.get("screw"))
    except Exception as ex:
        log.append("[주의] {}: 구멍 기능 생성 실패 → 원통으로 대신 생성 ({})".format(el.name, ex))
        make_cylinder(work, el, frame, plate)


NX_HOLE_LOG = []   # (이름, 표준, 종류, 관통, 카운터보어 지름, 깊이) 또는 대체 사유


def _val(expr):
    try:
        return float(expr.Value)
    except Exception:
        return float(expr.RightHandSide)


def screw_clearance(b, screw, hole_d, cbore_d, cbore_depth, through, name):
    """NX '나사 간격 구멍' + 카운터보어. 저널에서는 표준/크기 문자열을 넣어도 지름을
    다시 계산해 주지 않으므로, NX 표준 파일(NX_Screw_Clearance_Hole_Standard.xml)의
    ISO "Socket Head, 4762" Normal(H13) 값(fasteners.BOLT_TABLE)을 직접 넣는다.
    나사 유형 이름이 표준 파일과 다르면 NX 가 "나사 유형이 없습니다" 로 거부함."""
    H = _hb()
    b.Type = H.Types.ScrewClearanceHole
    b.ScrewClearanceHoleForm = H.HoleForms.Counterbored
    b.ScrewStandard, b.ScrewType, b.ScrewFitOption = NX_SCREW_STANDARD
    b.ScrewSize = screw
    b.ScrewClearanceHoleDiameter.RightHandSide = fmt(hole_d)
    b.ScrewClearanceCounterboreDiameter.RightHandSide = fmt(cbore_d)
    b.ScrewClearanceCounterboreDepth.RightHandSide = fmt(cbore_depth)
    if through:
        _enum(b, "HoleDepthLimitOption", "HoleDepthLimitOptions", ["ThroughBody", "UntilNext"])
    NX_HOLE_LOG.append((name, "나사 간격 구멍 ISO Socket Head 4762 {} Normal(H13): 관통 ø{:g}, 카운터보어 ø{:g} x {:g}"
                        .format(screw, hole_d, cbore_d, cbore_depth)))
    return True


def hole_feature(work, frame, target, start_local, direction, kind, diameter=None, cbore_d=None,
                 cbore_depth=None, through=True, depth=None, thread=None, thread_depth=None,
                 tap_drill=None, name=None, screw=None):
    args = (work, frame, target, start_local, direction, kind, diameter, cbore_d, cbore_depth,
            through, depth, thread, thread_depth, tap_drill, name)
    if kind == "counterbore" and screw:
        try:
            return _hole_feature(*args, screw=screw)
        except Exception as ex:
            NX_HOLE_LOG.append((name, "나사 간격 구멍 실패({}) → 일반 카운터보어로 생성".format(ex)))
    return _hole_feature(*args)


def _hole_feature(work, frame, target, start_local, direction, kind, diameter=None, cbore_d=None,
                  cbore_depth=None, through=True, depth=None, thread=None, thread_depth=None,
                  tap_drill=None, name=None, screw=None):
    H = _hb()
    b = work.Features.CreateHolePackageBuilder(NXOpen.Features.HolePackage.Null)
    try:
        # 저널로 만든 빌더는 공차가 0 이라 커밋 시 "공차 명세에는 세 개의 숫자가 필요합니다" 오류.
        # 대화상자 기본값(0.01)을 넣어 준다. (NX 1980 에서 확인)
        b.Tolerance = 0.01
        if kind == "threaded":
            _enum(b, "Type", "Types", ["ThreadedHole"])
            try:
                b.ThreadStandard = "Metric Coarse"
            except Exception:
                pass
            size = "{} x {}".format(*thread.split("x")) if "x" in thread else thread
            ok = False
            for cand in (size, thread, size.replace(" ", "")):
                try:
                    b.ThreadSize = cand
                    ok = True
                    break
                except Exception:
                    pass
            if not ok:
                raise ValueError("ThreadSize 설정 실패: " + thread)
            try:
                _enum(b, "ThreadLengthOption", "ThreadLengthOptions", ["Custom"])
            except Exception:
                pass
            _expr(b, ["ThreadDepth"], thread_depth)
            _expr(b, ["ThreadedHoleDepth", "HoleDepth"], depth)
        elif kind == "counterbore" and screw and screw_clearance(b, screw, diameter, cbore_d,
                                                                  cbore_depth, through, name):
            pass  # NX 나사 간격 구멍 (ISO 소켓헤드 Normal H13 값)
        else:
            _enum(b, "Type", "Types", ["GeneralHole"])
            if kind == "counterbore":
                _enum(b, "GeneralHoleForm", "HoleForms", ["Counterbored"])
                _expr(b, ["GeneralCounterboreDiameter"], cbore_d)
                _expr(b, ["GeneralCounterboreDepth"], cbore_depth)
                _expr(b, ["GeneralCounterboreHoleDiameter", "GeneralSimpleHoleDiameter",
                          "GeneralHoleDiameter"], diameter)
            else:
                _enum(b, "GeneralHoleForm", "HoleForms", ["Simple"])
                _expr(b, ["GeneralSimpleHoleDiameter", "GeneralHoleDiameter"], diameter)
            if through:
                _enum(b, "HoleDepthLimitOption", "HoleDepthLimitOptions", ["ThroughBody", "UntilNext"])
            else:
                _enum(b, "HoleDepthLimitOption", "HoleDepthLimitOptions", ["Value"])
                _expr(b, ["GeneralSimpleHoleDepth", "GeneralHoleDepth", "HoleDepth"], depth)

        b.BooleanOperation.Type = NXOpen.GeometricUtilities.BooleanOperation.BooleanType.Subtract
        b.BooleanOperation.SetTargetBodies([target])

        p_abs = NXOpen.Point3d(*frame.to_abs(start_local))
        pt = work.Points.CreatePoint(p_abs)
        rule = work.ScRuleFactory.CreateRuleCurveDumbFromPoints([pt])
        b.HolePosition.AddToSection([rule], pt, NXOpen.NXObject.Null, NXOpen.NXObject.Null,
                                    p_abs, NXOpen.Section.Mode.Create, False)
        # NX 1980 HolePackageBuilder 에는 방향 속성이 없다: 구멍은 점이 놓인 면의
        # 법선 반대(면 안쪽)로 뚫린다. 그래서 시작점을 항상 대상 바디의 면 위에 둔다.
        vec = tuple(c * direction for c in frame.z)
        for prop in ("HoleDirection", "Direction"):
            if hasattr(b, prop):
                try:
                    d = work.Directions.CreateDirection(p_abs, NXOpen.Vector3d(*vec),
                                                        NXOpen.SmartObject.UpdateOption.WithinModeling)
                    setattr(b, prop, d)
                except Exception:
                    pass
                break
        before = set(f.Tag for f in work.Features)
        try:
            feat = b.CommitFeature()
        except Exception:
            # NX 1980 에서 나사 구멍은 기능이 만들어진 뒤 "메모리 접근 위반" 을 던지는
            # 경우가 있음: 새 구멍 기능이 생겼으면 성공으로 본다.
            new = [f for f in work.Features if f.Tag not in before
                   and isinstance(f, NXOpen.Features.HolePackage)]
            if not new:
                raise
            feat = new[-1]
        if name:
            try:
                feat.SetName(name)
            except Exception:
                pass
        return feat
    finally:
        try:
            b.Destroy()
        except Exception:
            pass


def dump_hole_api(work):
    """구멍 기능 API 이름을 output/hole_api.txt 에 기록 (버전별 차이 진단용)."""
    try:
        b = work.Features.CreateHolePackageBuilder(NXOpen.Features.HolePackage.Null)
        try:
            names = [m for m in dir(b) if not m.startswith("_")]
            H = _hb()
            enums = []
            for en in dir(H):
                obj = getattr(H, en)
                if isinstance(obj, type) and en[0].isupper():
                    enums.append("{}: {}".format(en, ", ".join(x for x in dir(obj) if x[0].isupper())))
        finally:
            b.Destroy()
        p = os.path.join(ROOT, "output", "hole_api.txt")
        with io.open(p, "w", encoding="utf-8") as f:
            f.write("\n".join(names + [""] + enums))
    except Exception:
        pass


# ---------------------------------------------------------------- 출력

def _make_chamfer(work, edges, size):
    cb = work.Features.CreateChamferBuilder(NXOpen.Features.Feature.Null)
    try:
        cb.Option = NXOpen.Features.ChamferBuilder.ChamferOption.SymmetricOffsets
        try:
            cb.Method = NXOpen.Features.ChamferBuilder.OffsetMethod.EdgesAlongFaces
        except Exception:
            pass
        try:
            cb.FirstOffset = fmt(size)
        except Exception:
            cb.FirstOffsetExp.SetFormula(fmt(size))
        try:
            cb.Tolerance = 0.01
        except Exception:
            pass
        sc = work.ScCollectors.CreateCollector()
        rule = work.ScRuleFactory.CreateRuleEdgeDumb(edges)
        sc.ReplaceRules([rule], False)
        cb.SmartCollector = sc
        return cb.CommitFeature()
    finally:
        cb.Destroy()


def chamfer_plate(work, plate, plate_el, frame, res, cfg, log):
    """판 바깥 모서리(상자 12 모서리)와 포켓 입구(윗면 위 포켓 모서리) 모따기."""
    x0, y0, z0, x1, y1, z1 = plate_el.bounds()
    tol = 1e-3

    def on(v, a):
        return abs(v - a) < tol

    outer, entry = [], []
    for e in plate.GetEdges():
        try:
            p, q = e.GetVertices()
        except Exception:
            continue
        lp = frame.to_local((p.X, p.Y, p.Z))
        lq = frame.to_local((q.X, q.Y, q.Z))

        def nb(l):
            return sum([on(l[0], x0) or on(l[0], x1), on(l[1], y0) or on(l[1], y1), on(l[2], z0) or on(l[2], z1)])
        if nb(lp) >= 2 and nb(lq) >= 2 and sum(on(a, b) for a, b in zip(lp, lq)) >= 2:
            outer.append(e)
        elif on(lp[2], z1) and on(lq[2], z1):
            entry.append(e)
    if cfg.get("edge_chamfer") and outer:
        try:
            f = _make_chamfer(work, outer, cfg["edge_chamfer"])
            f.SetName("EDGE_CHAMFER")
            log.append("바깥 모서리 모따기 C{:g}: {}개 모서리".format(cfg["edge_chamfer"], len(outer)))
        except Exception as ex:
            log.append("[주의] 바깥 모서리 모따기 실패: {}".format(ex))
    if cfg.get("chamfer") and entry and res.info["mode"] == "rect":
        try:
            f = _make_chamfer(work, entry, cfg["chamfer"])
            f.SetName("POCKET_CHAMFER")
            log.append("포켓 입구 모따기 C{:g}: {}개 모서리".format(cfg["chamfer"], len(entry)))
        except Exception as ex:
            log.append("[주의] 포켓 입구 모따기 실패 (릴리프 ø2.2 와 겹침 가능): {}".format(ex))


def header_lines(res, cfg, how):
    b = res.bbox
    plate = res.by_role("plate")[0]
    return [
        "=== Nest Jig v0.6: {} ({} 모드) ===".format(cfg["label"], cfg["pocket_mode"]),
        "안착 방향: {}".format(how),
        "제품 크기(지그 좌표): {:.2f} x {:.2f} x {:.2f}".format(b[3] - b[0], b[4] - b[1], b[5] - b[2]),
        "플레이트: {}  재질: {}".format(plate.spec(), cfg["material"]),
        ("고정: 없음 (올려놓고 사용)" if cfg.get("mount") == "none" else
         "고정 볼트: {} x {}".format(res.bolt["spec"],
                                    len([e for e in res.elements if e.name.startswith("MOUNT_")]))),
    ]


def style(session, work, bodies, color):
    if not bodies:
        return
    dm = session.DisplayManager.NewDisplayModification()
    try:
        dm.ApplyToAllFaces = True
        dm.NewColor = color
        dm.Apply(bodies)
    finally:
        dm.Dispose()
    try:
        work.Layers.MoveDisplayableObjects(LAYER, bodies)
    except Exception:
        pass


def write_rows(path, rows):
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
