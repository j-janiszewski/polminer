# Seminar demo site

`index.html` is a generated, self-contained static presentation. It embeds its analysis data and has no runtime server or external assets.

From the repository root, with the project environment active and the local DuckDB database built:

```bash
python site/build.py
```

Open `site/index.html` directly in a browser. The generated page is an intentional deliverable; rebuild it after changing the local baseline or visualization payload.
