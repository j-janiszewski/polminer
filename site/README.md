# Site

`index.html` is a generated, self-contained page with no server or external assets. Rebuild it from the repository root, with the environment active and the local database built:

```bash
python site/build.py
```

- `template.html`: text, styles and charts. Edit this, not `index.html`.
- `parliament.py`: data for the opening map of the whole parliament.
- `coalition.py`: data for the coalition break-up. What each MP did later is listed by hand here and only used to judge the measures, never to compute them.
- `cover.png`: preview image for shared links and the main README. It is a 1200 × 630 screenshot of the opening; retake it if the opening changes.
