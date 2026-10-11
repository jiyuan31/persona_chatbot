# Activity Catalog

Only add activity JSON after its instructions and demonstration have been reviewed by a qualified professional. The importer rejects approved records without reviewer metadata, approved local demonstration media, instructions, and stop conditions. Review dates and media paths are checked again at retrieval time.

Use `backend.activity.models.ActivityCatalogInput` as the input schema, then import a reviewed catalog with:

```powershell
python -m backend.activity.ingestion resources/activities
```

No sample activities are marked approved here because no qualified reviewer or reviewed demonstrations were provided. Until reviewed resources are ingested, activity requests receive an unavailable response and no exercise is invented.