"""Seeded, bounded measurement trees for the pinned DCC and D-SI schemas."""
from random import Random

from vectors import SI
from vectors.measurements import PIDS, TIME, components, constant, pid, real_columns, region, reals
from vectors.schematron import add, base, find, si


FAMILIES = ("cartesian", "polar", "cartesian-columns", "polar-columns", "complex-local",
            "complex-shared", "correlated-constants", "nested-si", "nested-dcc", "nested-mixed")


def measurement(seed, index):
    rng = Random(f"dcc-rc4/measurements/v1/{seed}/{index}")
    family = FAMILIES[index % len(FAMILIES)]
    framework = rng.choice(tuple(PIDS))
    shape = rng.choice(("rectangular", "ellipsoidal"))
    doc = base()
    find(doc, "uniqueIdentifier").text = f"DCC-{seed}-{index}"
    find(doc, "reportTitle")[0].text = rng.choice(("µV & Ω", "Druck < 10 Pa", "Prüfung Δ", "校准证书"))
    data = find(doc, "data")
    data.clear()
    data.set("refId", "meter")

    def number(positive=False):
        scale = rng.randint(1, 7)
        sign = "" if positive or rng.randrange(2) else "-"
        return f"{sign}{rng.randrange(100)}.{rng.randrange(10 ** scale):0{scale}d}0"

    def complex_value(parent, polar, *, compact=False, shared=False, row=0):
        z = si(parent, "complexListXMLList" if compact else "complex")
        components(z, framework, polar, compact=compact, shared=shared, index=row % 2)
        count = 1
        if not compact:
            z.find(SI + "uniqueIDXMLList").text = f"z{row}a z{row}b"
        else:
            count = rng.randint(2, 6)
            z.find(SI + "labelXMLList").text = " ".join(f"U{i}" for i in range(count))
            z.find(SI + "dateTimeXMLList").text = " ".join(f"2024-02-29T12:{i:02d}:00Z" for i in range(count))
        for field in z:
            if field.tag.startswith(SI + "value"):
                field.text = " ".join(number("Magnitude" in field.tag) for _ in range(count))
        if not shared:
            suffix = "XMLList" if compact else ""
            region(si(z, "measurementUncertaintyBivariate" + suffix), shape, compact=compact, polar=polar)

    def nested_si(quantity):
        group = si(quantity, "hybrid")
        for level in range(rng.randint(2, 5)):
            group = si(group, "list")
            si(group, "label", f"Level-{level}")
            if rng.randrange(2):
                si(group, "dateTime", TIME)
        reals(si(group, "realList"), framework, bool(rng.randrange(2)))
        real_columns(si(group, "realListXMLList"), framework)
        complex_value(group, bool(rng.randrange(2)), compact=True)

    if family.startswith("nested-") and family != "nested-si":
        parent = data
        for level in range(rng.randint(2, 5)):
            parent = add(parent, "list")
            parent.set("id", f"group{level}")
            add(add(parent, "name"), "content", f"Channel {level} & Δ")
            if rng.randrange(2):
                add(parent, "dateTime", TIME)
        for i in range(rng.randint(2, 5)):
            quantity = add(parent, "quantity")
            quantity.attrib.update({"index": str(i), "id": f"reading{i}"})
            if i == 0 and family == "nested-mixed":
                nested_si(quantity)
            elif i % 2:
                complex_value(quantity, bool(rng.randrange(2)), row=i)
            else:
                constant(quantity, framework, f"ref{i}", number())
        return doc

    quantity = add(data, "quantity")
    if family == "nested-si":
        nested_si(quantity)
    elif family == "correlated-constants":
        group = si(quantity, "hybrid")
        coefficient = rng.choice(("-0.750", "0.250", "0.000", "0.9000"))
        for i in range(2):
            node = constant(group, framework, f"ref{i}", number())
            corr = si(node, "correlations")
            si(corr, "valueCorrelation", coefficient)
            si(corr, "correlatedQuantityID", f"ref{1-i}")
    elif family.startswith("complex-"):
        shared = family == "complex-shared"
        polar = bool(rng.randrange(2))
        series = si(si(quantity, "hybrid"), "complexList")
        if shared:
            pid(series, framework, 0, shared=True)
            si(series, "listUnit", r"\volt")
            if polar:
                si(series, "listUnitPhase", r"\radian")
            pid(series, framework, 1, shared=True)
            if polar:
                pid(series, framework, 2, shared=True)
            region(si(series, "listMeasurementUncertaintyBivariate"), shape, polar=polar)
        for i in range(rng.randint(2, 5)):
            complex_value(series, polar, shared=shared, row=i)
    else:
        complex_value(quantity, family.startswith("polar"), compact=family.endswith("-columns"))
    return doc
