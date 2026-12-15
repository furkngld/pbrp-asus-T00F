# PitchBlack Recovery Project (PBRP) for ASUS Zenfone 5 (T00F / T00J)

Minimal PBRP device tree and GitHub Actions build workflow for ASUS Zenfone 5 (`T00F`, Intel Atom Z2560 `clovertrail` / `x86`).

- **Architecture:** `x86` (`atom`, no SSE4.2)
- **Packaging:** Custom Intel OSIP (`pack_intel` + `base_images/recovery.img`)
- **Partition size limit:** `16,384,000` bytes (32,000 × 512 bytes)
- **Kernel:** Prebuilt `bzImage` from LineageOS 18.1 (`T00F`)
