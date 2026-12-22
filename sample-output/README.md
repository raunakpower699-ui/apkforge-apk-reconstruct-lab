# Sample output (produced by this build, not hand-written)

A real job run of the backend in this repository against
`com.politedroid_4.apk` (18 KB, signed v1, one DEX, five resources).

| File | What it is |
| --- | --- |
| `com.politedroid-1.3-reconstructed.zip` | The generated project archive the client downloads |
| `reconstruction-report.json` | `reconstruction-report.json` from inside that ZIP |
| `job-summary.json` | What the Result screen shows |
| `job.log` | The job's own timestamped log |
| `root-listing.json` | `GET /jobs/{id}/tree` output for the archive root |

Run facts:

- Status `PARTIAL`, progress 100, 18/18 stages, 0.07 s.
- Package `com.politedroid`, version `1.3` (code 4), label `Polite Droid`.
- 10 classes / 34 methods parsed from `classes.dex`; 5 resource files; 14 value resources.
- `PARTIAL` because `jadx` and `apktool` are not installed in this sandbox, so method
  bodies are declarations only. The report lists that as a gap.
- `rebuild: NOT_ATTEMPTED` because Gradle is not installed. Reconstruction success and
  rebuild success are reported separately, as specified.
- ZIP SHA-256 `c14b634a63ed15320adf1af8594fe63579bba62d0985b69b48096f492c9c6afa`.

Open the ZIP to see the layout described in `docs/ARCHITECTURE.md`:
`app/src/main/java/…`, `app/src/main/res/…`, `analysis/…`, `extracted/…`,
`checksums.sha256`.
