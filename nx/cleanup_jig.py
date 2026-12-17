# -*- coding: utf-8 -*-
"""Nest Jig 저널이 만든 피처(이름 기준)를 지웁니다. Ctrl+Z 로 되돌릴 수 있습니다."""
import NXOpen
PREFIX = ("NEST_PLATE", "GUIDE_", "MOUNT_", "DOWEL_", "POCKET", "CORNER_", "FINGER_NOTCH_", "MAGNET_", "EDGE_CHAMFER")
s = NXOpen.Session.GetSession()
w = s.Parts.Work
feats = [f for f in w.Features if (f.Name or "").startswith(PREFIX)]
mark = s.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Nest Jig 정리")
if feats:
    s.UpdateManager.AddObjectsToDeleteList(feats)
    s.UpdateManager.DoUpdate(mark)
lw = s.ListingWindow
lw.Open()
lw.WriteLine("지운 피처: {}".format(len(feats)))
