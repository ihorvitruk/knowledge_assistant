# Test fixtures

`sample.epub` and `sample.docx` are real files made by pandoc from `sample.md`, so the book readers
are tested on the structure that real tools produce, not only on files we built by hand.
To make them again:

```bash
cd tests/fixtures
pandoc sample.md -o sample.epub --metadata title="Sample Survival Book" --metadata author="Jane Author" --metadata lang=en
pandoc sample.md -o sample.docx --metadata title="Sample Survival Book" --metadata author="Jane Author"
```

The tests do not need pandoc: they read the committed files.
