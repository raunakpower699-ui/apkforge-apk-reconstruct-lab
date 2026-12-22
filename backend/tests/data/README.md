# Test fixtures

These are real compiled Android artefacts, taken from the public
[androguard](https://github.com/androguard/androguard) test corpus
(`tests/data/`, Apache-2.0 project). They are third-party applications used only as
parser input; they are not part of this project's code and are not redistributed as
anything but test data.

| File | Used by |
| --- | --- |
| `hello-world.apk` | AXML, ARSC, DEX, certificate and full-pipeline tests |
| `com.politedroid_4.apk` | chunked upload + job integration test (small, fast) |
| `FieldsTest.dex` | DEX parser test |
| `AndroidManifest.xml` | binary XML parser test |

More samples (multidex, native libraries, malformed manifests) live in the same
upstream repository; `fetch_fixtures.sh` pulls the optional extras.
