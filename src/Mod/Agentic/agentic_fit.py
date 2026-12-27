# SPDX-License-Identifier: LGPL-2.1-or-later
"""Interference and clearance between objects, for the clearance_check tool.

An assembly (an imported circuit board, for instance) can have thousands of
solids, and an exact distance between two detailed solids can take a minute.
The bounding boxes decide which solids, and then which faces, are close enough
to matter; the exact calculation runs on those only.
"""

import heapq
import json

import FreeCAD
import Part

from agentic_shapes import _bbox, _is_container, _is_datum, _num, _object, _shape_of, _vec

MAX_PAIRS = 2_000_000  # solid pairs of one call; about two seconds of box comparisons
MIN_VOLUME = 1e-6  # mm^3; less than this in common is contact, not interference
TOUCHING = 1e-6  # mm; boxes closer than this may belong to shapes that touch


class _Piece:
    """One solid (or, for an object without solids, its surfaces) in global coordinates."""

    def __init__(self, obj, shape, solid):
        self.obj = obj
        self.shape = shape
        self.solid = solid
        self.box = _box_of(shape)
        self._faces = None

    def faces(self):
        """The faces with their boxes, or the shape itself when it has none."""
        if self._faces is None:
            self._faces = [(_box_of(f), f) for f in self.shape.Faces] or [(self.box, self.shape)]
        return self._faces


def _box_of(shape):
    bb = shape.BoundBox
    return (bb.XMin, bb.YMin, bb.ZMin, bb.XMax, bb.YMax, bb.ZMax)


def _gap(a, b):
    """The distance between two boxes: a lower bound for the distance of their contents."""
    dx = max(a[0] - b[3], b[0] - a[3], 0.0)
    dy = max(a[1] - b[4], b[1] - a[4], 0.0)
    dz = max(a[2] - b[5], b[2] - a[5], 0.0)
    return (dx * dx + dy * dy + dz * dz) ** 0.5


def _global_shape(obj):
    """The object's shape where it is in the document, with every container's placement."""
    # A link shows the attributes of its target; only getShape() places it as a link.
    shape = Part.getShape(obj) if obj.isDerivedFrom("App::Link") else _shape_of(obj)
    if shape.isNull():
        raise ValueError(f"{obj.Name} has no shape")
    # Not getGlobalPlacement(): a link has none.
    containers = FreeCAD.Placement()
    container = obj.getParentGeoFeatureGroup()
    while container is not None:
        containers = container.Placement.multiply(containers)
        container = container.getParentGeoFeatureGroup()
    if not containers.isIdentity():
        shape = shape.copy(False)  # the object's own shape cannot be changed
        shape.Placement = containers.multiply(shape.Placement)
    return shape


def _is_ingredient(obj):
    """Whether another shape, other than a container, uses this one."""
    return any(hasattr(user, "Shape") and not _is_container(user) for user in obj.InList)


def _collect(obj, named, pieces, skipped):
    """Append the pieces of an object, or of everything an App::Part or a group contains."""
    if _is_container(obj):
        for child in obj.Group:
            if child.isDerivedFrom("App::Origin") or _is_datum(child):
                continue
            if not child.Visibility and _is_ingredient(child):
                # The base or tool of a boolean, hidden by it. A visible one may be a
                # real part that only has a sketch attached, so it stays in.
                skipped.append(child.Name)
                continue
            _collect(child, False, pieces, skipped)
        return
    try:
        shape = _global_shape(obj)
    except ValueError:
        if named:
            raise
        skipped.append(obj.Name)
        return
    if shape.Solids:
        found = [_Piece(obj, solid, True) for solid in shape.Solids]
    elif shape.Faces or (named and shape.Vertexes):
        found = [_Piece(obj, shape, False)]
    elif named:
        raise ValueError(f"{obj.Name} has an empty shape")
    else:
        return  # a sketch or a wire inside a container takes no space
    for piece in found:
        if max(abs(v) for v in piece.box) >= 1e99:
            raise ValueError(f"{obj.Name} is infinite; clearance needs bounded shapes")
    pieces.extend(found)


def _pieces(doc, names, skipped):
    pieces = []
    for name in names:
        before = len(pieces)
        _collect(_object(doc, name), True, pieces, skipped)
        if len(pieces) == before:
            raise ValueError(f"{name} contains no shapes")
    return pieces


def _common(a, b):
    """The shape two solids share, or None."""
    boxes = [box for box, _ in b.faces()]
    crossing = any(_gap(fa, fb) <= TOUCHING for fa, _ in a.faces() for fb in boxes)
    if crossing:
        common = a.shape.common(b.shape)
        return common if common.Solids and abs(common.Volume) > MIN_VOLUME else None
    # No surfaces meet, so one solid is either outside the other or completely inside.
    if a.shape.isInside(b.shape.Vertexes[0].Point, TOUCHING, False):
        return b.shape
    if b.shape.isInside(a.shape.Vertexes[0].Point, TOUCHING, False):
        return a.shape
    return None


def _distance(a, b, limit):
    """(distance, point on a, point on b), or None when it is not below limit."""
    pairs = []
    for i, (box_a, _) in enumerate(a.faces()):
        for j, (box_b, _) in enumerate(b.faces()):
            gap = _gap(box_a, box_b)
            if gap < limit:
                pairs.append((gap, i, j))
    pairs.sort()
    best = None
    for gap, i, j in pairs:
        if gap >= limit:
            break
        distance, points, _ = a.faces()[i][1].distToShape(b.faces()[j][1])
        if distance < limit:
            limit = distance
            best = (distance, points[0][0], points[0][1])
    return best


def _pair_names(a, b):
    return {
        "object": a.obj.Name,
        "label": a.obj.Label,
        "against": b.obj.Name,
        "againstLabel": b.obj.Label,
    }


def clearance_check(payload):
    args = json.loads(payload)
    doc = FreeCAD.getDocument(args["document"])
    required = float(args.get("minClearance") or 0.0)
    limit = int(args.get("limit") or 20)
    skipped = []
    first = _pieces(doc, args["objects"], skipped)
    second = _pieces(doc, args["against"], skipped)
    shared = {p.obj.Name for p in first} & {p.obj.Name for p in second}
    if shared:
        raise ValueError(f"in both objects and against: {', '.join(sorted(shared)[:5])}")
    if len(first) * len(second) > MAX_PAIRS:
        raise ValueError(
            f"too many solids to compare ({len(first)} x {len(second)}); name fewer objects"
        )

    # One entry per pair of objects, whatever the number of solids they have.
    overlaps = {}
    close = {}
    closest = None
    best = float("inf")

    queue = [(_gap(a.box, b.box), i, j) for i, a in enumerate(first) for j, b in enumerate(second)]
    heapq.heapify(queue)
    while queue:
        gap, i, j = heapq.heappop(queue)
        # Nothing further away can be the closest pair or closer than required.
        if gap > TOUCHING and gap >= max(best, required):
            break
        a, b = first[i], second[j]
        key = (a.obj.Name, b.obj.Name)
        if gap <= TOUCHING and a.solid and b.solid:
            common = _common(a, b)
            if common is not None:
                entry = overlaps.setdefault(key, {**_pair_names(a, b), "volume": 0.0, "box": None})
                entry["volume"] += abs(common.Volume)
                box = common.BoundBox
                entry["box"] = box if entry["box"] is None else entry["box"].united(box)
                best = 0.0
                continue
        found = _distance(a, b, max(best, required))
        if found is None:
            continue
        distance, on_a, on_b = found
        entry = {**_pair_names(a, b), "distance": distance, "points": [_vec(on_a), _vec(on_b)]}
        if distance < best:
            best = distance
            closest = entry
        if distance < required and (key not in close or distance < close[key]["distance"]):
            close[key] = entry

    interferences = sorted(overlaps.values(), key=lambda e: -e["volume"])
    too_close = sorted(
        (e for key, e in close.items() if key not in overlaps), key=lambda e: e["distance"]
    )
    for entry in interferences:
        entry["volume"] = _num(entry["volume"])
        entry["boundBox"] = _bbox(entry.pop("box"))
    for entry in too_close + ([closest] if closest else []):
        entry["distance"] = _num(entry["distance"])

    result = {
        "document": doc.Name,
        "ok": not interferences and not too_close,
        "minClearance": required,
        "minDistance": _num(best),
        "interferenceCount": len(interferences),
        "interferences": interferences[:limit],
        "tooCloseCount": len(too_close),
        "tooClose": too_close[:limit],
        "solids": {
            "objects": sum(p.solid for p in first),
            "against": sum(p.solid for p in second),
        },
    }
    if closest is not None and not interferences:
        result["closest"] = closest
    surfaces = sorted({p.obj.Name for p in first + second if not p.solid})
    if surfaces:
        result["withoutVolume"] = surfaces
    if skipped:
        result["skipped"] = skipped
    return json.dumps(result)
