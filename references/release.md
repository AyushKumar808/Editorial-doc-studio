# Independent release

The automatic build returns READY_FOR_REVIEW and a candidate. Nothing in the working repository can force an unrestricted shell to use its own rules. For official deliveries, separate the author, reviewer and release permissions. No private key is bundled.

## One-time setup

1. On a trusted release machine, install an independently pinned, read-only copy of this skill including the same policy, media library, engine, fonts and package lock. Never run a copy of publish.py supplied by the author. Keep the release directory writable only by the publisher. Use a clean Python environment and trusted OpenSSL.
2. Generate the reviewer's key on their own machine or use an existing organization-controlled signing service. Do not paste secrets into chat or store private keys on the build computer. The commands below use an encrypted RSA key. Keep its passphrase private.

```sh
openssl genpkey -algorithm RSA -aes-256-cbc -pkeyopt rsa_keygen_bits:3072 -out reviewer-private.pem
openssl pkey -in reviewer-private.pem -pubout -out reviewer.pem
```

3. Install only reviewer.pem alongside trusted publish.py. Verify the public key fingerprint through an independent channel. Prevent author writes to this file. A replacement public key from an untrusted project must never be used.
4. In CI, run pipeline.py from a pinned copy on an isolated worker without signing credentials. Use protected branch and artifact permissions. The reviewer should obtain the worker's audit directly, rather than trusting an author-supplied status. Prefer a separate clean release host that never executes chapters, plugins or other project code. Keep the full input tree and hidden .studio directory when transferring the job. Preserve bytes and filenames. A new tool version or changed media library requires rebuilding.

## One decision per complete film

Inspect the candidate in full, narration, selected script, quotes, references, any inapplicable features, source context and licences, chapter art, screenshots, labels, AI disclosures, credits, QA frames and audio critique. Reject fabricated receipts, nonrepresentative footage, mismatched figures, misleading axes, internal placeholders and unexplained warnings. Check the candidate hash against audit.json and review the actual audited project. Signing someone else's JSON without inspecting the evidence defeats the review.

PROJECT/.studio/latest.json identifies the latest run. In that run's review.json retain audit_sha256, set decision to APPROVE, identify the reviewer, set only completed reviewed items to true and describe any resolutions in notes. If in doubt, request corrections and a fresh run. Never sign a test or a failed run.

From the reviewer machine, sign the exact completed review.json bytes. Transfer review.json and review.sig back to the same run on the trusted release host. The private key stays with the reviewer.

```sh
openssl dgst -sha256 -sign /private/reviewer-private.pem -out review.sig review.json
```

On the release host, run from the trusted skill directory. Use a fresh output directory outside the project.

```sh
python -E -s publish.py --project /jobs/demo --out /releases/demo-v1
```

The publisher checks the signature, checklist, audit digest, complete gate set, rules, toolkit hash, input inventory, generated files and delivery hashes. Successful output contains final.mp4, CREDITS.md, CREDITS.txt, audit.json, review.json, review.sig and release.json. Preserve the signed evidence. Share only the movie and required credits publicly. For independent verification check the signature with the pinned key, the digest of audit.json against review.json and the digest of final.mp4 against artifacts["candidate.mp4"] in that audit. Never trust release.json alone.
