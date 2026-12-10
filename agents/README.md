# Agent notes

This folder is the project memory for data collection and later modeling.

Read these files before changing a collector or a model. A model that pools settlement closes is out of date. The required split is in `methodologies.md` under "keep each settlement close as its own detection problem."

- `data-sources.md` records endpoints, field meanings, and sample windows.
- `methodologies.md` records which collection method is in use and which methods were rejected.
- `bugs.md` records API quirks that already cost a debugging session.

Add a note when you hit a bug, learn a concept that the next agent will need, or try a second method for the same goal. The project rule in `.cursor/rules/agent-notes.mdc` states the same requirement.

Keep notes factual. Include the date and the endpoint or file.
