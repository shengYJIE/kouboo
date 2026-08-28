# Candidate 2c824cc immutable tree evidence

Compared commits `31f2a083e9a2127346f9def10dca4a72ab1c0d2f` and `2c824cc85712b3719ff0e7c646bb9efa1fc46f28`:

| Tree | SHA at both commits |
|---|---|
| `gpu_worker` | `93032e301a707ebe47811ec079c650930df21b4b` |
| `infra` | `aaee502c5c33c4579fcc3a1a9aac82b5728c634a` |
| `scripts` | `ce8c49470e05a7be9ba96786ca7f049b824f33e3` |

The command `git diff --name-only 31f2a08 2c824cc -- gpu_worker infra scripts` returned no paths. This proves the GPU/deployment source tree did not change in the Douyin-only candidate commit; it does not replace a raw benchmark archive tagged with `2c824cc`.
