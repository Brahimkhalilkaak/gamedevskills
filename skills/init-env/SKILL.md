---
name: init-env
description: >-
  Use when the ask to create a new project / init the environement
---

# Project Structure :

```
├───Concept-art # Contain concept art and reference
├───Export      # Asset exported from blender / unreal
├───UE          # Unreal engine project
├───Blender     # Blender project
└───tools       # Shared game-dev tools (Blender add-ons, utilities)
```

## Setup Steps
1. Create the folders above (`Concept-art`, `Export`, `UE`, `Blender`).
2. Clone the shared tools repository into `tools/`:
   ```bash
   git clone https://github.com/Brahimkhalilkaak/tools.git tools
   ```
