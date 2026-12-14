# CROWD product tour

`../images/crowd-demo.gif` is a 12-second looping screenshot tour for the GitHub README. It uses committed web and Expo screenshots, adds captions and labels practice-only behavior. It is an animated product walkthrough, not a live screen recording.

Rebuild it from the repository root with:

```powershell
python docs/demo/build_tour.py
```

The source screenshots live in `docs/images`. Update them when the public UI changes, then regenerate the GIF. Keep the practice-only disclaimer visible and avoid showing private buyer data, credentials or real payment details.
