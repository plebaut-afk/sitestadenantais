import glob
import json
import os
import re
import unicodedata
import xml.etree.ElementTree as ET
from datetime import datetime, timezone

POULE_CLUBS = [
    {"id": "stade-nantais", "name": "Stade Nantais", "aliases": ["stade nantais", "nantes", "sn"]},
    {"id": "annonay", "name": "Annonay", "aliases": ["annonay", "csa", "ano"]},
    {"id": "drancy", "name": "Drancy", "aliases": ["drancy", "udsd", "drancy saint denis", "dra"]},
    {"id": "floirac", "name": "Floirac", "aliases": ["floirac", "cmf", "flo"]},
    {"id": "geneve", "name": "Genève", "aliases": ["geneve", "servette", "srcg", "gen"]},
    {"id": "langon", "name": "Langon", "aliases": ["langon", "sl", "lan"]},
    {"id": "macon", "name": "Mâcon", "aliases": ["macon", "as m", "mac"]},
    {"id": "marmande", "name": "Marmande", "aliases": ["marmande", "usm", "mar"]},
    {"id": "rumilly", "name": "Rumilly", "aliases": ["rumilly", "rcsr", "rum"]},
    {"id": "saint-medard", "name": "Saint-Médard", "aliases": ["saint medard", "smrc", "smd"]},
    {"id": "salles", "name": "Salles", "aliases": ["salles", "uss", "sal"]},
    {"id": "stade-metropolitain", "name": "Stade Métropolitain", "aliases": ["stade metropolitain", "asv", "sme", "villeurbanne"]},
]


def norm(val):
    if not val:
        return ""
    s = unicodedata.normalize("NFD", str(val))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()
    return s


def resolve_club(raw_name):
    n = norm(raw_name)
    if not n:
        return {"id": "inconnu", "name": "Non précisée"}
    if n == "dra":
        return {"id": "drancy", "name": "Drancy"}
    for club in POULE_CLUBS:
        for alias in club["aliases"]:
            na = norm(alias)
            if n == na or (len(na) >= 3 and na in n):
                return {"id": club["id"], "name": club["name"]}
    slug = re.sub(r"\s+", "-", n)
    return {"id": "club-" + slug, "name": str(raw_name).strip()}


def parse_round(val):
    if not val:
        return None
    s = str(val).strip()
    m = re.search(r"(\d+)\s*(?:e|ème|ère)?\s*journ[ée]e", s, re.IGNORECASE)
    if m:
        return "J" + str(int(m.group(1)))
    m = re.search(r"(?:^|\s|_)J\s*0*(\d+)(?:\s|_|$)", s, re.IGNORECASE)
    if m:
        return "J" + str(int(m.group(1)))
    return None


def is_marked_point(pt):
    labels = pt["labels"]
    q = norm(labels.get("Qualité", "") or labels.get("Qualite", ""))
    fin = norm(labels.get("Fin d'action", ""))
    res = norm(labels.get("Résultat", "") or labels.get("Resultat", ""))
    all_text = norm(" ".join(labels.values()))
    return (
        q == "positif"
        or "marque" in fin
        or "marque" in res
        or "marque" in all_text
    )


def merge_intervals_sec(intervals):
    if not intervals:
        return 0.0
    pts = sorted((min(float(a), float(b)), max(float(a), float(b))) for a, b in intervals if max(float(a), float(b)) > min(float(a), float(b)))
    if not pts:
        return 0.0
    total = 0.0
    cur_s, cur_e = pts[0]
    for s, e in pts[1:]:
        if s <= cur_e:
            cur_e = max(cur_e, e)
        else:
            total += (cur_e - cur_s)
            cur_s, cur_e = s, e
    total += (cur_e - cur_s)
    return round(total, 1)


def parse_xml_file(xml_path):
    file_name = os.path.basename(xml_path)
    tree = ET.parse(xml_path)
    root = tree.getroot()

    header_node = root.find(".//TechSport")
    header_text = (header_node.text or "").strip() if header_node is not None else ""
    match_label = re.sub(r"\.xml$", "", file_name, flags=re.IGNORECASE)
    if header_text:
        m = re.search(r"Match\s*:\s*(.+?)(?:\s*-\s*Export|$)", header_text, re.IGNORECASE)
        match_label = m.group(1).strip() if m else header_text

    round_name = parse_round(match_label) or parse_round(header_text) or parse_round(file_name) or "Hors J"

    all_inst = root.findall(".//instance")
    with_per = [n for n in all_inst if n.find("periode") is not None]
    active_nodes = with_per if with_per else all_inst

    parsed = []
    for idx, node in enumerate(active_nodes):
        id_node = node.find("ID") if node.find("ID") is not None else node.find("id")
        per_node = node.find("periode")
        start_node = node.find("start")
        end_node = node.find("end")
        code_node = node.find("code")

        inst_id = (id_node.text or str(idx + 1)).strip() if id_node is not None else str(idx + 1)
        per = (per_node.text or "1").strip() if per_node is not None else "1"
        try:
            start = float((start_node.text or "0").strip()) if start_node is not None else 0.0
        except ValueError:
            start = 0.0
        try:
            end = float((end_node.text or str(start)).strip()) if end_node is not None else start
        except ValueError:
            end = start
        code = (code_node.text or "").strip() if code_node is not None else ""

        labels = {}
        for lbl in node.findall("label"):
            g_node = lbl.find("group")
            t_node = lbl.find("text")
            g = (g_node.text or "").strip() if g_node is not None else ""
            t = (t_node.text or "").strip() if t_node is not None else ""
            if g and t:
                labels[g] = t

        parsed.append({"id": inst_id, "per": per, "start": start, "end": end, "code": code, "labels": labels})

    pts_instances = [p for p in parsed if norm(p["labels"].get("Evenement", "")) == "points"]
    used_pts = set()

    sz_raw = [
        p
        for p in parsed
        if "entree dans les 22" in norm(p["labels"].get("Critère 4", ""))
        or re.match(r"^sz(\s+.*)?$", p["code"], re.IGNORECASE)
    ]

    sz_events = []
    for idx, sz in enumerate(sz_raw):
        club = resolve_club(sz["labels"].get("Equipe") or sz["code"].split(" - ")[0])
        c4 = norm(sz["labels"].get("Critère 4", ""))
        c1_sz = norm(sz["labels"].get("Critère 1", ""))
        c6 = (sz["labels"].get("Critère 6", "") or "").strip()
        fin = (sz["labels"].get("Fin d'action", "") or "").strip()
        nc6 = norm(c6)
        nfin = norm(fin)

        is_positive = (
            nc6.startswith("essai")
            or nc6.startswith("penalite")
            or "marque" in nfin
            or "cpp obtenu" in nfin
            or (nc6.startswith("cpp") and not nc6.startswith("cpp vs"))
        )

        next_same_start = float("inf")
        for j in range(idx + 1, len(sz_raw)):
            nxt_club = resolve_club(sz_raw[j]["labels"].get("Equipe") or sz_raw[j]["code"].split(" - ")[0])
            if nxt_club["id"] == club["id"]:
                next_same_start = sz_raw[j]["start"]
                break

        points = 0
        is_entree_22 = "entree dans les 22" in c4
        has_essai_c1 = "essai" in c1_sz or nc6.startswith("essai")

        if is_entree_22 and has_essai_c1:
            is_pen_try = "penalite" in c1_sz or "penalite" in nc6 or "penalite" in nfin
            points += 7 if is_pen_try else 5

            for pt in pts_instances:
                if pt["id"] in used_pts:
                    continue
                pt_club = resolve_club(pt["labels"].get("Equipe") or pt["code"].split(" - ")[0])
                if pt_club["id"] != club["id"] or pt["per"] != sz["per"]:
                    continue
                nc1 = norm(pt["labels"].get("Critère 1", ""))
                if "essai" in nc1 and (sz["start"] - 10) <= pt["start"] <= min(sz["end"] + 25, next_same_start):
                    used_pts.add(pt["id"])

            transfo_found = None
            for pt in pts_instances:
                if pt["id"] in used_pts:
                    continue
                pt_club = resolve_club(pt["labels"].get("Equipe") or pt["code"].split(" - ")[0])
                if pt_club["id"] != club["id"] or pt["per"] != sz["per"]:
                    continue
                nc1 = norm(pt["labels"].get("Critère 1", ""))
                if "transfo" in nc1 and (sz["end"] - 5) <= pt["start"] <= (sz["end"] + 70) and is_marked_point(pt):
                    transfo_found = pt
                    break

            if transfo_found is not None:
                used_pts.add(transfo_found["id"])
                points += 2

        is_cpp_3pts = "cpp 3" in nc6 or "cpp + 3" in nc6 or nc6 == "cpp 3pts"
        pen_point_found = None
        for pt in pts_instances:
            if pt["id"] in used_pts:
                continue
            pt_club = resolve_club(pt["labels"].get("Equipe") or pt["code"].split(" - ")[0])
            if pt_club["id"] != club["id"] or pt["per"] != sz["per"]:
                continue
            nc1 = norm(pt["labels"].get("Critère 1", ""))
            if ("penalite" in nc1 or "drop" in nc1) and (sz["start"] - 5) <= pt["start"] <= min(sz["end"] + 70, next_same_start) and is_marked_point(pt):
                pen_point_found = pt
                break

        if is_cpp_3pts or pen_point_found is not None:
            if pen_point_found is not None:
                used_pts.add(pen_point_found["id"])
            if points < 3 or not is_entree_22:
                points = 3

        sz_events.append(
            {
                "clubId": club["id"],
                "clubName": club["name"],
                "round": round_name,
                "fileName": file_name,
                "matchLabel": match_label,
                "points": points,
                "isPositive": is_positive,
            }
        )

    melee_events = []
    faute_events = []
    seq_by_per_club = {}
    all_seq_by_per = {}
    marques_events = []
    seen_pts_keys = set()

    for p in parsed:
        ev = norm(p["labels"].get("Evenement", ""))
        nc = norm(p["code"])

        is_seq = (
            nc == "sequence"
            or nc.startswith("sequence ")
            or ev == "sequence"
            or ev == "sequence de jeu"
            or nc.endswith(" sequence de jeu")
        )
        if is_seq:
            club_seq = resolve_club(p["labels"].get("Equipe") or p["code"].split(" - ")[0])
            per_key = str(p["per"] or "1")
            key = f"{per_key}||{club_seq['id']}"
            seq_by_per_club.setdefault(key, []).append((p["start"], p["end"]))
            all_seq_by_per.setdefault(per_key, []).append((p["start"], p["end"]))

        if ev == "melee" or "melee" in nc:
            club = resolve_club(p["labels"].get("Equipe") or p["code"].split(" - ")[0])
            c1 = (p["labels"].get("Critère 1", "") or "").strip()
            nc1 = norm(c1)
            melee_events.append(
                {
                    "clubId": club["id"],
                    "clubName": club["name"],
                    "round": round_name,
                    "fileName": file_name,
                    "matchLabel": match_label,
                    "isWon": nc1.startswith("gagne"),
                    "isLost": nc1.startswith("perdu"),
                }
            )
        if ev.startswith("faute r") or "faute reglement" in nc:
            club = resolve_club(p["labels"].get("Equipe") or p["code"].split(" - ")[0])
            c4_raw = (p["labels"].get("Critère 4", "") or "").strip()
            faute_events.append(
                {
                    "clubId": club["id"],
                    "clubName": club["name"],
                    "round": round_name,
                    "fileName": file_name,
                    "matchLabel": match_label,
                    "motif": c4_raw if c4_raw else "Non renseignée",
                }
            )
        if ev == "points":
            qual_raw = (p["labels"].get("Qualité") or p["labels"].get("Qualite") or "").strip()
            if norm(qual_raw) == "positif":
                club_pt = resolve_club(p["labels"].get("Equipe") or p["code"].split(" - ")[0])
                c1_raw = (p["labels"].get("Critère 1") or p["labels"].get("Critere 1") or "").strip()
                c3_raw = (p["labels"].get("Critère 3") or p["labels"].get("Critere 3") or "").strip()
                mark_type = c3_raw if c3_raw else "Pénalité/Drop hors 22M"
                dedup_key = (
                    str(p["per"] or "1"),
                    round(p["start"] * 100),
                    round(p["end"] * 100),
                    club_pt["id"],
                    norm(c1_raw),
                    norm(mark_type),
                )
                if dedup_key not in seen_pts_keys:
                    seen_pts_keys.add(dedup_key)
                    nc1_pt = norm(c1_raw)
                    nmark_pt = norm(mark_type)
                    if "essai de penalite" in nc1_pt or "essai de penalite" in nmark_pt:
                        pts_val = 7
                    elif "essai" in nc1_pt:
                        pts_val = 5
                    elif "transfo" in nc1_pt or "transfo" in nmark_pt:
                        pts_val = 2
                    else:
                        pts_val = 3

                    marques_events.append(
                        {
                            "clubId": club_pt["id"],
                            "clubName": club_pt["name"],
                            "round": round_name,
                            "fileName": file_name,
                            "matchLabel": match_label,
                            "critere1": c1_raw or "Non précisé",
                            "critere3Raw": c3_raw,
                            "markType": mark_type,
                            "points": pts_val,
                            "isHors22M": not bool(c3_raw),
                        }
                    )

    eff_by_club = {}
    for key, ivs in seq_by_per_club.items():
        _, club_id = key.split("||", 1)
        eff_by_club[club_id] = round(eff_by_club.get(club_id, 0.0) + merge_intervals_sec(ivs), 1)

    eff_total = round(sum(merge_intervals_sec(ivs) for ivs in all_seq_by_per.values()), 1)

    file_meta = {
        "name": file_name,
        "matchLabel": match_label,
        "round": round_name,
        "szCount": len(sz_events),
        "meleeCount": len(melee_events),
        "fauteCount": len(faute_events),
        "marquesCount": len(marques_events),
        "effectiveSeconds": eff_total,
        "effectiveSecondsByClub": eff_by_club,
    }
    return file_meta, sz_events, melee_events, faute_events, marques_events


def load_existing_json(path):
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
    return {
        "version": "2.0",
        "competition": "Nationale 2 - Poule 1",
        "files": [],
        "szEvents": [],
        "meleeEvents": [],
        "fauteEvents": [],
        "marquesEvents": [],
        "toucheRows": [],
    }


def main():
    output_path = "saison-nationale2-poule1.json"
    db = load_existing_json(output_path)

    xml_files = sorted(glob.glob("xml-matchs/**/*.xml", recursive=True))
    existing_files = [f for f in db.get("files", []) if isinstance(f, dict)]
    existing_sz = [e for e in db.get("szEvents", []) if isinstance(e, dict)]
    existing_melee = [e for e in db.get("meleeEvents", []) if isinstance(e, dict)]
    existing_fautes = [e for e in db.get("fauteEvents", []) if isinstance(e, dict)]
    existing_marques = [e for e in db.get("marquesEvents", []) if isinstance(e, dict)]

    xml_names = {os.path.basename(xf) for xf in xml_files}

    kept_files = [f for f in existing_files if f.get("name") not in xml_names]
    kept_sz = [e for e in existing_sz if e.get("fileName") not in xml_names]
    kept_melee = [e for e in existing_melee if e.get("fileName") not in xml_names]
    kept_fautes = [e for e in existing_fautes if e.get("fileName") not in xml_names]
    kept_marques = [e for e in existing_marques if e.get("fileName") not in xml_names]

    new_files = []
    new_sz = []
    new_melee = []
    new_fautes = []
    new_marques = []
    indexed_summary = []

    for xf in xml_files:
        try:
            f_meta, s_ev, m_ev, fr_ev, mq_ev = parse_xml_file(xf)
            new_files.append(f_meta)
            new_sz.extend(s_ev)
            new_melee.extend(m_ev)
            new_fautes.extend(fr_ev)
            new_marques.extend(mq_ev)
            indexed_summary.append({
                "name": f_meta["name"],
                "round": f_meta["round"],
                "szCount": f_meta["szCount"],
                "marquesCount": f_meta["marquesCount"],
                "effectiveSeconds": f_meta["effectiveSeconds"],
            })
        except Exception as exc:
            indexed_summary.append({"name": os.path.basename(xf), "error": str(exc)})

    db["updatedAt"] = datetime.now(timezone.utc).isoformat()
    db["files"] = kept_files + new_files
    db["szEvents"] = kept_sz + new_sz
    db["meleeEvents"] = kept_melee + new_melee
    db["fauteEvents"] = kept_fautes + new_fautes
    db["marquesEvents"] = kept_marques + new_marques
    db["xmlFilesIndexed"] = indexed_summary

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
