# Legal and ethical use

This tool reconstructs project structure from a compiled APK. That is a normal
activity in security review, malware analysis, interoperability work and recovering
your own lost builds. It is also an activity that can infringe rights if pointed at
someone else's application.

## What you may use it for

- APKs you built yourself, or whose source you lost.
- Applications you own or have written permission to analyse.
- Malware and suspicious samples you are investigating.
- Interoperability or research where your local law permits it.

## What you should not do

- Repackage and redistribute someone else's application.
- Strip licence checks, ads or protections from software you do not own.
- Publish reconstructed source of a third-party app.
- Use it in a jurisdiction or under a contract that forbids it.

The tool itself does not bypass protections, does not execute uploaded code and does
not install the APK on the server. It extracts, decodes and reports.

## Output is a reconstruction, not the original

The backend labels everything "Reconstructed Android Project" and the report carries
this sentence:

> Reconstructed Android Project. Files were recovered from the compiled APK; this is
> not the original developer source code and byte-for-byte identity with it is not
> guaranteed.

Concretely:

- Method bodies are only present if a decompiler engine ran, and even then they are a
  decompiler's rendering of bytecode, not the author's file.
- Comments, formatting, generics where erased, local variable names and line numbers
  are gone. ProGuard/R8-renamed symbols stay renamed.
- ProGuard rules, signing keys and the original Gradle configuration do not exist
  inside an APK.
- Native `.so` files are binaries. Nothing here converts machine code back to C/C++.
- A successful reconstruction does not imply the project will build. Rebuild state is
  reported separately (`SUCCESS` / `FAILED` / `NOT_ATTEMPTED`).

## Third-party tooling

External engines are optional and are never bundled:

| Tool | Licence | Used for |
| --- | --- | --- |
| jadx | Apache-2.0 | Java source bodies from DEX |
| apktool | Apache-2.0 | resource decoding, smali |
| baksmali | BSD-3-Clause | smali disassembly |
| cryptography | Apache-2.0 / BSD | PKCS#7 certificate parsing |
| FastAPI, SQLAlchemy, Uvicorn | MIT / BSD | backend runtime |

Enable only the engines whose licences you accept, and keep the notices they require
when you redistribute an image that contains them.

## Data handling

Uploaded APKs are untrusted input. They are stored per job, never executed, and
deleted with the job. Analysis subprocesses run with a stripped environment and no
network by default (`WORKER_NETWORK_DISABLED=1`). Signing certificates extracted from
an APK are public data, but they identify the publisher — treat the report as
potentially sensitive if you analyse third-party software.
