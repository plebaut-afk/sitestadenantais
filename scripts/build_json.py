import glob
import json
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timezone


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
        "toucheRows": [],
    }


def main():
    output_path = "saison-nationale2-poule1.json"
    db = load_existing_json(output_path)

    xml_files = sorted(glob.glob("xml-matchs/**/*.xml", recursive=True))
    parsed_files = []

    for xf in xml_files:
        try:
            tree = ET.parse(xf)
            root = tree.getroot()
            instances_count = len(root.findall(".//instance"))
            parsed_files.append(
                {
                    "name": os.path.basename(xf),
                    "path": xf,
                    "instances": instances_count,
                }
            )
        except Exception as exc:
            parsed_files.append(
                {
                    "name": os.path.basename(xf),
                    "path": xf,
                    "error": str(exc),
                }
            )

    db["updatedAt"] = datetime.now(timezone.utc).isoformat()
    db["xmlFilesIndexed"] = parsed_files

    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
