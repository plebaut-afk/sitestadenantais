name: Mise à jour JSON depuis XML

on:
  push:
    paths:
      - 'xml-matchs/**'
  workflow_dispatch:

permissions:
  contents: write

jobs:
  build-json:
    runs-on: ubuntu-latest
    steps:
      - name: Récupérer le dépôt
        uses: actions/checkout@v4

      - name: Installer Python
        uses: actions/setup-python@v5
        with:
          python-version: '3.11'

      - name: Compiler les XML en JSON
        run: python scripts/build_json.py

      - name: Enregistrer le JSON mis à jour dans le dépôt
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
          git add saison-nationale2-poule1.json
          if ! git diff --staged --quiet; then
            git commit -m "Mise à jour automatique saison-nationale2-poule1.json depuis XML"
            git push
          fi
