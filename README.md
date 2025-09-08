
# USPTO Office Actions Dashboard (Prototype)

A quick Streamlit app to explore Office Actions and allowance signals by **art unit** and **examiner**.
It expects a JSON shaped like the file you provided (a list of applications, each with an `office_actions` array).

## Run locally

```bash
pip install -r requirements.txt
streamlit run app.py
```

- By default the app looks for `final_with_allowable_subject_matter.json` in the same folder.
- Or use the file uploader in the left sidebar.

## Deploy (fast)

- Put `app.py`, `requirements.txt`, and your JSON in a public Git repo.
- Connect the repo to Streamlit Community Cloud and deploy.
- Set the working directory so the JSON is alongside `app.py`, or upload via the sidebar.

## Notes

- Examiner names are heuristically parsed from Office Action text; refine the regex if you have a structured field.
- Rejection types use both provided `unique_rejection_types` and quick text parsing (`101`, `102(a)-(g)`, `103`, `112(a/b/f)`, and double patenting).
- Allowability rates use the per-office-action field `allowable_subject_matter` if present.
- Add more groupings (e.g., CPC class, assignee) by editing the groupby sections in `app.py`.
