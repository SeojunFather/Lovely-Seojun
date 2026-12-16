"""지그 구성요소 BOM을 CSV로 저장합니다 (엑셀에서 바로 열리도록 UTF-8 BOM 포함)."""
import csv
import io


HEADER = ["No", "품명", "구분", "규격(mm)", "재질", "수량", "비고"]

ROLE_LABEL = {
    "plate": "베이스",
    "rest_pad": "받침 패드",
    "locator": "로케이터",
    "clamp": "클램프",
}


def bom_rows(layout):
    """같은 구분·규격·재질은 한 줄로 묶어 수량을 셉니다."""
    groups = []
    index = {}
    for e in layout.elements:
        key = (e.role, e.spec(), e.material)
        if key in index:
            groups[index[key]][1].append(e.name)
        else:
            index[key] = len(groups)
            groups.append((e, [e.name]))
    rows = []
    for no, (e, names) in enumerate(groups, 1):
        rows.append([no, ", ".join(names), ROLE_LABEL.get(e.role, e.role),
                     e.spec(), e.material, len(names), e.note])
    return rows


def write_bom_csv(layout, path):
    with io.open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(HEADER)
        w.writerows(bom_rows(layout))
    return path
