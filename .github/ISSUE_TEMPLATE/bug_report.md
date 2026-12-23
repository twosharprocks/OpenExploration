---
name: Reproducible problem
about: Report a failed command, unexpected measurement or map issue using synthetic data
title: ""
---

Please use a synthetic example. Omit site names, coordinates, photographs, file paths from your machine, raw logs and run.json. These may disclose sensitive locations or personal details.

### Environment

Give the output of `python -m caveflow --version`, Python version, operating system, optional packages and relevant external tool versions.

### Steps to reproduce

Start with `python -m caveflow demo trial` or a small invented input. Show the exact commands using relative paths. If you used a storage profile, substitute generic folders.

### Expected and actual results

Include the first relevant error with identifying details removed. For geometry or scale differences, include units, axes, checks held out of the fit and the expected tolerance.
