---
name: EcoArch Assistant
description: A framed architectural survey sheet for photos, field conditions, and reviewable reports.
colors:
  ink: "#25241f"
  muted: "#696459"
  line: "#c7c1b4"
  control-line: "#8c8679"
  accent: "#efb63d"
  accent-hover: "#e3a727"
  accent-active: "#d49a1f"
  paper: "#f5f3ed"
  source: "#f8f5ed"
  wash: "#ede7d9"
  white: "#fffdf7"
  error: "#a33025"
  error-wash: "#fcece5"
  warning: "#775418"
  warning-wash: "#fff1cd"
  focus: "#8f5d00"
  success: "#46523c"
  ink-hover: "#474338"
  secondary-active: "#dfd6c5"
  disabled-text: "#797366"
  disabled-fill: "#e6e1d6"
typography:
  display:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: "clamp(2.25rem, 4.45vw, 4.35rem)"
    fontWeight: 490
    lineHeight: 1.02
    letterSpacing: "-.04em"
  headline:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: "clamp(1.2rem, 2vw, 1.5rem)"
    fontWeight: 600
    lineHeight: 1.2
    letterSpacing: "-.03em"
  title:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: "1rem"
    fontWeight: 650
    lineHeight: 1.4
  body:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: ".875rem"
    fontWeight: 600
    lineHeight: 1.5
  button:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: ".875rem"
    fontWeight: 600
    lineHeight: 1.4
  helper:
    fontFamily: '"Golos Text", system-ui, sans-serif'
    fontSize: ".875rem"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  control: ".45rem"
  sheet: ".875rem"
spacing:
  "6": ".375rem"
  "8": ".5rem"
  "10": ".625rem"
  "12": ".75rem"
  "16": "1rem"
  "18": "1.125rem"
  "20": "1.25rem"
  "24": "1.5rem"
  "28": "1.75rem"
  "32": "2rem"
  "40": "2.5rem"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: ".625rem 1rem"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
    textColor: "{colors.ink}"
  button-primary-active:
    backgroundColor: "{colors.accent-active}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: ".625rem 1rem"
  button-secondary-hover:
    backgroundColor: "{colors.wash}"
  button-secondary-active:
    backgroundColor: "{colors.secondary-active}"
  button-ink:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.white}"
    typography: "{typography.button}"
    rounded: "{rounded.control}"
    padding: ".625rem 1rem"
  button-ink-hover:
    backgroundColor: "{colors.ink-hover}"
  button-disabled:
    backgroundColor: "{colors.disabled-fill}"
    textColor: "{colors.disabled-text}"
  field:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.control}"
    padding: ".625rem .75rem"
  source-panel:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    padding: "clamp(1.25rem, 3vw, 2.5rem)"
  report-panel:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    padding: "clamp(1.25rem, 3vw, 2.5rem)"
  panel-heading:
    backgroundColor: "{colors.white}"
    textColor: "{colors.ink}"
    typography: "{typography.headline}"
    padding: "0"
  warning-note:
    backgroundColor: "{colors.warning-wash}"
    textColor: "{colors.warning}"
    typography: "{typography.helper}"
    padding: ".75rem"
---

# EcoArch Assistant design system

## Purpose

EcoArch helps architects and students inspect a site before proposing improvements. The home screen introduces the survey with a courtyard example. The workspace lets the visitor record site conditions, examine AI suggestions, check observations on site and save a PDF. The journal keeps current and earlier surveys accessible from the header.

## Colour and type

Warm paper frames a light working surface. Near-black ink carries text, the active stage, photo upload and PDF download. Amber marks the start action, the current step number, forward actions, focus indicators and the two observation points on the example photograph. Thin neutral rules separate fields and records.

The local Golos Text variable font covers the Cyrillic interface. The second line of the home title uses weight 680. Introductory copy runs to 43ch with line-height 1.6. Report paragraphs run to 70ch with line-height 1.7. Form fields use a 1rem font. Short labels sit above the fields.

## Home

The heading «Архитектурный анализ участка» and the primary action sit next to a photograph of a courtyard after rain. Two callouts identify the approach to the bench and drainage. The caption identifies it as a training example. The responsive JPEGs `public/courtyard-preview-small.jpg` and `public/courtyard-preview.jpg` are reduced versions of the generated project image `public/example-courtyard.jpg`. The full example loads when the visitor chooses it in the workspace.

A short guide describes taking the photo, studying the analysis and preparing a report. Below 38rem, the introduction and action come before the image, followed by the guide in a single column.

## Workspace and journal

The container has a maximum width of 79rem. The workspace header shows the current survey state, save feedback and recovery action when applicable. The three stage links share one track. Each link opens its panel and keeps the current card in memory. The selected link has an ink background, a numbered amber circle and `aria-current="step"`.

- **Участок.** Photo capture and the example action sit beside the site name, city, light conditions and task. Leaving the capture stage turns off the camera.
- **Разбор с ИИ.** Topic, optional question and the current photo sit beside the findings. Follow-up questions and previous analyses have their own disclosures. Changed input triggers a note beside earlier findings. Model selection and key entry belong in the local launcher.
- **Проверка и отчёт.** The field checklist and actual check count sit beside the designer’s conclusion. The method disclosure contains guidance and source links. A visitor can open this stage for manual work with AI disconnected. The concluding actions complete the survey or download its PDF.

Below 44rem the columns within each stage stack. At 34rem and below, short labels keep all three links on one sticky row. At 22rem and below, paired fields and check labels with long values stack. Actions wrap with at least a 2.75rem target. Opening a card or switching stages focuses a heading. When the site name is needed for the report, the interface opens the photo stage and focuses the title field.

The journal displays named records with save dates, search, draft/completed filters and a visible count. Local and conflicting copies have explicit text states. The local-copy hint also appears when a filter hides a pending copy. «Скачать сохранение» and «Восстановить» sit together.

## Controls and feedback

The main working sheet has a thin frame and a .875rem radius. Workspace controls use a .45rem radius. Section headings use dark type on the light sheet. Secondary actions have an outlined treatment. The upload control shows the same focus outline as a button through `:focus-within`. Editable fields use a stronger control border and a visible text caret. Captured photos retain their proportions, and text areas expand vertically.

Use plain Russian messages next to the action that needs attention. Recoverable errors use ink text on neutral paper and describe the next step. Busy and stale states use the amber warning wash. Save confirmations use muted olive. Delete controls have a red hover state in journal records.

Control transitions last 160ms. The analysis result has one 180ms reveal. Reduced-motion settings turn off the transition, reveal and spatial motion.

