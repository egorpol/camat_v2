---
title: Notebook workspace
---

# Notebook workspace

Use `locate_workspace` to find a source checkout or an existing tutorial
workspace, `activate_workspace` to register it for the current session, and
`prepare_notebook` to set up a notebook session. `fetch_tutorial_workspace`
downloads the tutorial notebooks and example corpus from a GitHub source
archive or copies them from another Git remote using a sparse clone.

[`camat-fetch-tutorials`](../cli.md#camat-fetch-tutorials) runs the fetch from
the command line. See [Cloud notebooks](../cloud-notebooks.md) for Jupyter4NFDI,
Colab, and local setup.

::: camat.notebook_workspace
    options:
      members:
        - DEFAULT_DEST_NAME
        - DEFAULT_REPO
        - TUTORIAL_PATHS
        - WORKSPACE_ENV
        - activate_workspace
        - fetch_tutorial_workspace
        - find_camat_root
        - is_source_checkout
        - is_tutorial_workspace
        - locate_workspace
        - main
        - prepare_notebook
