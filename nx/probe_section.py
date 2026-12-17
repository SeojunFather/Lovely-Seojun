# -*- coding: utf-8 -*-
"""진단: 제품 단면 곡선(Section Curve) API 확인. 결과는 output/probe_section.txt"""
import io
import os
import sys
import traceback

import NXOpen
import NXOpen.Features
import NXOpen.UF

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from jig_designer.frame import Frame  # noqa: E402

out = []
s = NXOpen.Session.GetSession()
w = s.Parts.Work
uf = NXOpen.UF.UFSession.GetUFSession()
try:
    bodies = [b for b in w.Bodies if b.IsSolidBody and not (b.Name or "").startswith(("NEST", "GUIDE"))]
    prod = bodies[0]
    out.append("product: {} ({} bodies)".format(prod.Name, len(bodies)))
    m = w.ModelingViews.WorkView.Matrix
    xv = (m.Xx, m.Xy, m.Xz)
    zv = (m.Zx, m.Zy, m.Zz)
    fr = Frame.from_bottom_normal(tuple(-c for c in zv), hint_x=xv)
    out.append("frame z: {}".format(fr.z))
    # 제품 바닥 높이(로컬): 정점들 중 최소
    zs = []
    for e in prod.GetEdges():
        try:
            p, q = e.GetVertices()
            zs += [fr.to_local((p.X, p.Y, p.Z))[2], fr.to_local((q.X, q.Y, q.Z))[2]]
        except Exception:
            pass
    zmin, zmax = min(zs), max(zs)
    out.append("local z range: {:.3f} ~ {:.3f}".format(zmin, zmax))
    for name in ("CreateSectionCurveBuilder",):
        out.append("Features has {}: {}".format(name, hasattr(w.Features, name)))
    import math
    for dz in (0.05, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0):
        zc = zmin + dz
        org = tuple(c * zc for c in fr.z)
        plane = w.Planes.CreatePlane(NXOpen.Point3d(*org), NXOpen.Vector3d(*fr.z),
                                     NXOpen.SmartObject.UpdateOption.WithinModeling)
        b = w.Features.CreateSectionCurveBuilder(NXOpen.Features.Feature.Null)
        b.ObjectsToSection.Add(prod)
        b.SectionPlanes.Add(plane)
        b.Associative = False
        b.Commit()
        objs = b.GetCommittedObjects()
        b.Destroy()
        out.append("H {:.2f} n={}".format(dz, len(objs)))
        for o in objs:
            t = type(o).__name__
            if t == "Line":
                sp, ep = o.StartPoint, o.EndPoint
                a = fr.to_local((sp.X, sp.Y, sp.Z))
                c = fr.to_local((ep.X, ep.Y, ep.Z))
                out.append("L {:.4f} {:.4f} {:.4f} {:.4f}".format(a[0], a[1], c[0], c[1]))
            else:
                try:
                    pts = []
                    for k in range(9):
                        u = o.GetParameterRange if False else None
                    # 호/곡선: 끝점 + 중간점 몇 개
                    ev = NXOpen.UF.UFSession.GetUFSession().Eval
                    hnd = ev.Initialize2(o.Tag)
                    lim = ev.AskLimits(hnd)
                    for k in range(9):
                        tt = lim[0] + (lim[1] - lim[0]) * k / 8.0
                        pt, d1 = ev.Evaluate(hnd, 0, tt)
                        q = fr.to_local((pt[0], pt[1], pt[2]))
                        pts.append("{:.4f} {:.4f}".format(q[0], q[1]))
                    ev.Free(hnd)
                    out.append("C " + " ".join(pts))
                except Exception as ex:
                    out.append("C? {} {}".format(t, ex))
        s.UpdateManager.AddObjectsToDeleteList(list(objs) + [plane])
        s.UpdateManager.DoUpdate(s.SetUndoMark(NXOpen.Session.MarkVisibility.Invisible, "probe"))
except Exception:
    out.append(traceback.format_exc())
p = os.path.join(ROOT, "output", "probe_section.txt")
with io.open(p, "w", encoding="utf-8") as f:
    f.write("\n".join(out) + "\n")
lw = s.ListingWindow
lw.Open()
lw.WriteLine("probe done: " + p)
