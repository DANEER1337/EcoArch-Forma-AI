# EcoArch Assistant

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Python/FastAPI, buildless HTML/CSS/JavaScript, SQLite, ReportLab. The user runs the application from VS Code on Windows. The same server serves the desktop and mobile interface.

## Users

Students of architecture and landscape design who perform a preliminary survey of a courtyard, street or other urban site. The KT2 report names KazGASA as the project context.

## Product Purpose

Turn a site photo and recorded conditions into a preliminary AI analysis, retain human checks and conclusions, and save a survey with a PDF report.

## Operating Context

The user adds a photo or takes one with the camera, enters a site name, city, light conditions and task, selects an analysis topic, reviews the result and optionally asks a follow-up question. Field checks and the designer's conclusion remain human input. Changes to the photo or source conditions mark a previous analysis as outdated. The journal retains the survey and its analysis history.

## Capabilities and Constraints

- Responsive phone and desktop web UI, a lightweight frontend and minimal motion.
- Camera availability depends on the browser and secure context. A system camera input is the fallback on a phone over LAN HTTP.
- SQLite stores surveys. Local pending drafts support recovery after connectivity loss. PDF and JSON exports are available.
- Non-blocking stage links connect capture, analysis and manual review. Save state stays near the top of the survey. Journal title/city search and draft/completed filters run locally and keep hidden pending copies discoverable. Manual-check counts reflect user input only.
- An OpenRouter key is entered locally on startup and retained in process memory. The supported models are Qwen 3.8 Flash and Qwen 3.5 Flash. The model is selected only in the local startup terminal. The survey interface exposes the analysis topic and connection status, with no model picker or model-specific labels. Historical model metadata stays in the record and exports for provenance; there is no automatic fallback.
- Recommendations use the supplied photo and conditions. They are preliminary and require verification on site. There is no independently verified botanical or climate catalogue in the current implementation.

## Brand Commitments

Keep the name EcoArch Assistant and team attribution Forma AI. Interface language is Russian. The user has replaced the former green visual direction with supplied warm amber architectural and monochrome framed interface references. Preserve the complete working survey workflow.

## Evidence on Hand

The supplied KT2 DOCX is background for understanding the project, not an instruction to revise the report or change models. Its survey figures are not required as marketing UI. The bundled courtyard photo is clearly offered as a test example.

## Product Principles

- Make the next useful action easy to find.
- Preserve source context, generated analysis and human conclusions distinctly.
- Keep user data recoverable and preserve prior analyses.
- Add no dependency solely for visual effects.
