"""Validate the destination clock before adding percussion parts to a score-partwise document."""

from fractions import Fraction
from xml.dom import minidom
import xml.etree.ElementTree as ET

from .writer import serialize


def verify_alignment(root, bars, quarter):
    if root.tag != "score-partwise" or root.find("part-list") is None or not root.findall("part"):
        raise ValueError("Expected an uncompressed score-partwise MusicXML score")
    for part in root.findall("part"):
        existing = part.findall("measure")
        if len(existing) != len(bars):
            raise ValueError(f"Measure count mismatch: score has {len(existing)}, source has {len(bars)}")
        divisions = 0
        meter = None
        for xml, bar in zip(existing, bars):
            cursor = extent = Fraction(0)
            if xml.get("number") != str(bar["number"]):
                raise ValueError(f"Measure numbering mismatch at {bar['number']}")
            for item in xml:
                if item.tag == "attributes":
                    divisions = int(item.findtext("divisions", str(divisions)))
                    time = item.find("time")
                    if time is not None:
                        meter = int(time.findtext("beats","0")), int(time.findtext("beat-type","0"))
                        if cursor or meter != (bar["beats"],bar["beat_type"]):
                            raise ValueError(f"Meter mismatch in measure {bar['number']}")
                elif item.tag in ("note", "backup", "forward") and item.find("chord") is None:
                    if divisions <= 0:
                        raise ValueError("Invalid MusicXML divisions")
                    duration = Fraction(int(item.findtext("duration","0")) * quarter, divisions)
                    cursor += -duration if item.tag == "backup" else duration
                    if cursor < 0:
                        raise ValueError("MusicXML cursor precedes the measure")
                    extent = max(extent,cursor)
            if meter != (bar["beats"],bar["beat_type"]) or extent != bar["end_tick"]-bar["start_tick"]:
                raise ValueError(f"Timing mismatch in part {part.get('id')} measure {bar['number']}")


def append_parts(path, score, *, include_dynamics=True):
    data = path.read_bytes()
    try:
        root = ET.fromstring(data)
    except ET.ParseError as error:
        raise ValueError(f"Invalid base MusicXML: {error}") from error
    first = next(iter(score["parts"].values()))
    verify_alignment(root, first["staves"][0]["voices"][0]["measures"], score["ticks_per_quarter_candidate"])
    provenance = {x.get("name"):x.text for x in root.findall("identification/miscellaneous/miscellaneous-field")}
    for key,value in score["provenance"].items():
        if key in provenance and provenance[key] != str(value):
            raise ValueError(f"Base score {key} mismatch")
    names = {p.findtext("part-name") for p in root.findall("part-list/score-part")}
    if names.intersection(score["parts"]):
        raise ValueError("A percussion part with this name already exists in the base score")
    used = {node.get("id") for node in root.iter() if "id" in node.attrib}
    drums = minidom.parseString(serialize(score, used, include_dynamics=include_dynamics))
    document = minidom.parseString(data)
    listing = document.getElementsByTagName("part-list")[0]
    for tag,parent in (("score-part",listing),("part",document.documentElement)):
        for node in drums.getElementsByTagName(tag):
            parent.appendChild(document.importNode(node, deep=True))
    return document.toxml(encoding="utf-8")
