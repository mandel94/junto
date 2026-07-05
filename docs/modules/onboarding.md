# User Onboarding Wizard

**Module:** `onboarding/`

# Junto Onboarding Module Documentation

## Overview

The `onboarding` module is a critical part of the User Onboarding Wizard subsystem in Junto. It handles the multi-step process of collecting user data through Streamlit, synthesizing this information into a narrative profile using an LLM, and saving it along with its embedding for future reference.

## Key Classes

- None (This module consists primarily of functions)

## Key Functions

1. **`run()`**
   - This function initializes the onboarding wizard and manages the overall flow.
   
2. **`_step_a(answers)`**
   - Collects initial responses from the user in Step A.

3. **`_step_b(answers)`**
   - Collects additional data or clarifies information collected in Step B.

4. **`_step_c(answers)`**
   - Further collects details and finalizes input for Step C.

5. **`_step_d(answers)`**
   - Final step to validate the collected information from the user.

6. **`_step_summary(answers)`**
   - Summarizes the collected answers before synthesizing the profile text.

7. **`_synthesize_profile(answers)`**
   - Uses an LLM (via `ollama`) to generate a narrative profile text based on the user's responses.

8. **`_save_to_db(answers, profile_text, embedding)`**
   - Saves the synthesized profile text and its embedding in the database for future use.

## Workflow / Usage

1. **Initialization**: The `run()` function starts by creating Streamlit UI elements.
2. **Data Collection**:
   - Users are guided through four steps (`_step_a`, `_step_b`, `_step_c`, `_step_d`) where they provide their information.
3. **Summary and Validation**: After all data is collected, the `._step_summary()` function reviews the answers to ensure completeness and accuracy.
4. **Profile Synthesis**: The LLM is invoked via `_synthesize_profile(answers)` to generate a narrative profile text.
5. **Saving Data**: Finally, `_save_to_db(answers, profile_text, embedding)` stores the profile and its embedding in the database.

## Configuration

- `config/settings.yaml`: This configuration file may contain settings such as LLM model parameters or Streamlit UI configurations that affect this module's behavior.

## Dependencies

- **External Libraries**:
  - `streamlit` for creating the user interface.
  - `ollama` for interacting with the language model (LLM).
  
- **Internal Modules**:
  - `json`: Used for handling JSON data.
  - `logging`: For logging events and errors.
  - `pathlib.Path`: For file path manipulations.

## Error Handling

The module includes basic error handling to manage potential issues such as user input validation, LLM API failures, or database connection errors. Specific error cases are logged using the Python `logging` module for easy debugging and monitoring.

Example of logging an error:
```python
import logging

try:
    # Attempt some operation
    pass
except Exception as e:
    logging.error(f"An error occurred: {e}")
```

By following these steps, the onboarding process ensures that user data is collected accurately and efficiently before being processed by Junto's backend systems.
