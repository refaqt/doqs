# Role module templates

Copy these into a role module: the folder that holds the **job** a bought part
fills, such as `modules/compact-stage/modules/linear-guide/`. See
[`docs/roles.md`](../../docs/roles.md) and
[`docs/requirements-to-cad.md`](../../docs/requirements-to-cad.md).

| Template | Copy to | Purpose |
|---|---|---|
| `role-okh.toml` | `<role module>/okh.toml` | `[role]`, one `[[role.realisation]]` per brand, the consumed interface |
| `cad/params/options/thk.csv` | `<role module>/cad/params/options/<realisation>.csv` | The parameter values that differ for one brand |
| `../sysml/module.sysml` | `<role module>/architecture/<job>.sysml` | The generic part and its interfaces, with no brand |
| `../sysml/realisations.sysml` | `<role module>/architecture/realisations.sysml` | One part def per brand: the only file that names a brand |
| `../sysml/configurations.sysml` | `<parent module>/architecture/configurations.sysml` | `variation` / `variant`, and the named configurations |

The parent module adds one `[[configuration]]` per combination to its own
`okh.toml`:

```toml
[[configuration]]
name    = "thk-rsf"
options = ["linear-guide#thk", "linear-encoder#rsf"]
```
