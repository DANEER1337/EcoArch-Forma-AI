# Site survey workspace

The EcoArch home screen introduces preliminary architectural site analysis. The primary link opens a three-stage survey. The header gives returning visitors direct access to the journal.

## Home

Lead with «Архитектурный анализ участка» and explain the outcome in plain Russian. A training photograph of the courtyard after rain marks the approach to the bench and the area where water collects. The responsive home previews come from the same generated courtyard image used by the example action. The caption identifies the example. On a phone the visitor reaches the start action before the photo.

## Survey

The current card has three directly accessible stages. The selected stage alone appears below the navigation. Use the active link’s ink fill and amber step number alongside its accessible current-step state.

1. **Участок.** Take or choose a photo, or try the supplied courtyard. Enter the site name and conditions alongside the image on a computer.
2. **Разбор с ИИ.** Choose the topic, review findings, compare them with the current photo and ask a follow-up. Earlier analyses remain available in the card.
3. **Проверка и отчёт.** Mark the items checked on site, write a conclusion and save the PDF. Manual checking stays accessible when AI is unavailable.

On phones the capture controls precede the conditions, and the three stage links stay together. Links can reopen a specific stage. Returning to a card focuses a heading, and leaving the photo stage closes the camera. Survey save state stays above the panel. Journal search, status filters, saved versions and backup/restore keep their existing behaviour.

## Visual treatment

Use the local Cyrillic Golos Text font, warm paper, ink and restrained amber. The light panel carries ordinary dark headings, clear field labels and small-radius controls. Amber marks actions and selected photo annotations. Errors use a readable, neutral message with a recovery action. Reduced motion disables the short control transitions and result reveal.

Sources of visual truth are `public/index.html`, `public/style.css` and `public/app.js`. The Impeccable 0.1.27 engine is available in the working cache for design checks.
