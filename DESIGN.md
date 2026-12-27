# Interface direction

"Sorted by colour" was chosen from three reviewed mock-ups. The owner asked for a minimal, modern interface with light and dark modes and a background they can change. This records what was built.

## Idea

Each type of item has one colour, and that colour means the same thing everywhere: the navigation, cards, sorting buttons, the Add form and the extension popup. Everything else stays quiet so the saved screenshots and words lead.

| Type | Colour |
|---|---|
| Inspiration | coral |
| Tool | green |
| Resource | blue |
| Prompt | violet |
| Note | yellow |

Do not use these five colours for decoration, and never rely on colour alone: a type always has its icon or its name too.

## Appearance

Settings, Appearance has three choices. They are saved with the library, so every device looks the same.

- Mode: match device, light, dark or black.
- Background colour: twelve hues.
- Strength: none, soft, medium or strong.

All neutral tones come from two variables, `--h` (hue) and `--c` (strength), in `oklch`. Lightness is fixed for each mode, so changing the background never changes how readable the text is. The default is dark, hue 270, soft. The extension uses the default tones and follows the browser's light or dark setting, because it cannot read the saved choice before it connects.

## Structure

- **Everything** opens first: all types together, newest first, in columns of cards. Search always covers the whole library.
- **Inspirations** leads with images at their own shape. A click opens the viewer.
- **Resources** is a list grouped by project. **Tools**, **Prompts** and **Notes** are cards.
- A card does the obvious thing when clicked: a link opens its website, a screenshot opens the viewer, a note or prompt opens for reading. The pencil edits.
- **Inbox** asks one question for each item, "where does it belong", answered with one tap. The message that follows offers Undo.
- **My workflow** is a read-only diagram of steps. On a narrow screen it becomes a list. **Skills** opens in the same reader.
- The Add button is locked to the type of the view. On Everything, and on the phone, it offers all types and keeps a draft for each one.
- An item with an image can be an Inspiration; one without cannot.
- Settings has five sections: Appearance, AI model, Devices, Your data and Account. `/#settings/devices` opens one directly. A saved AI key is never shown again.

## Phone

Below 820px the sidebar is replaced by a tab bar: Library, Inbox, Add, Search and More. Types are a row of tabs at the top. Dialogs rise from the bottom and are only as tall as their content. Touch targets are at least 44px.

## Extension

The popup saves as it opens, so one click is the whole action. It shows one status line, the item, then Open and Change. The circle beside the status turns while the page is being sorted, then takes the colour of the place it went to. Types appear only after Change, or when the item needs a decision.

## Type, shape and motion

- Onest, one variable font served from `/static`. No external font request.
- Surfaces are separated by tone, not by borders. Lines appear only where tone cannot do the work, such as the edge of a white screenshot on a light page.
- Cards have a 16px radius, controls 10px, and labels are pills.
- One primary button on each screen, in the text colour rather than a hue.
- Movement answers an action and lasts 160 to 320ms. Reduced motion removes it.
- Icons are Lucide, stored in `templates/icons.html`.
- The mark is three bars in coral, blue and green. `scripts/make_favicons.py` draws every size from the same shape.

## Rules

- The sign-in page is public, so it never shows anything that was saved.
- The content policy allows no inline styles or scripts. Set state with attributes such as `data-kind` and style it in `style.css`.
- Text keeps a contrast of at least 4.5:1 in every mode, hue and strength. Check all of them after changing a tone.
- Use native `<dialog>`, `<select>` and `<details>`. Escape and a click outside close a dialog.
