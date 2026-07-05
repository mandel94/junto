# Streamlit User Interface

**Module:** `ui/`

# ui Module Documentation

## Overview
The `ui` module serves as the user interface entry point for Junto, a job search agent built with Streamlit. This module is responsible for rendering the UI and integrating with various subsystems such as database connections and onboarding wizards.

## Key Functions

### `_has_profile`
- **Purpose:** Check if the user has an existing profile.
- **Usage:**
  ```python
  from ui import _has_profile
  
  if not _has_profile():
      print("User does not have a profile.")
  ```

## Workflow / Usage
1. **Initialization**: The module is initiated by running `streamlit run ui/app.py` from the project root.
2. **Database Connection**: Establishes a connection to the database using `get_connection()` from `db.connection`.
3. **Onboarding Wizard**: If the user does not have an existing profile, it runs the onboarding wizard via `run_onboarding()` from `onboarding.wizard`.

## Dependencies
- **External Libraries:**
  - `streamlit`: For building and rendering the Streamlit application.
  - `pathlib`: For handling file paths.

- **Internal Modules:**
  - `db.connection`: For database connection management.
  - `onboarding.wizard`: For handling user onboarding processes.

## Error Handling
The module handles errors by logging them using Streamlit’s built-in error handling mechanisms. It also provides fallbacks and user-friendly messages to guide the user through potential issues, such as missing profiles or connectivity problems with the database.

## Configuration
No specific settings from `config/settings.yaml` directly affect this module. However, it relies on configurations that are indirectly managed via environment variables and default settings in other parts of the application.

---

This documentation should provide a clear understanding of the `ui` module's role within Junto’s architecture and its interaction with other components.
