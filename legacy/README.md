# Legacy files (preserved, unchanged)

Everything here came with the original `IITM-main.zip`.

* `app_legacy.py` - original Flask server for the master-sheet editor. It was already inconsistent in the supplied project (`index.html` and `dataset_v2.xml` are not in the ZIP), so it is kept for reference and **not started** by the new platform.
* `output_all_values_search.html`, `output_fixed_autocomplete.html` - original single-file explorers. They are served by the new server at `/legacy/<file>` and read data from `/legacy/data/`.
* `IITM_Infrastructure_Master_Sheet_Updated_v2.html` - the spreadsheet editor UI (needs the legacy server's `/api/workbook`).
* `README_original.md` - the original README (documents the relationship model).
* `backups/qdrant-compat-smoke/` - an unused vector-store export. The new platform deliberately uses no vector database, embeddings or LLM.
