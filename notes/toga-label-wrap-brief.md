# Brief: word-wrapping Labels in Toga

Make `toga.Label` word-wrap to the width the layout gives it, instead of always being one line per explicit newline. Start with Android, but design it to work for every backend.

## The problem (from Temp Tracker: Toga 0.5.7, Samsung S24 Ultra, Android 16)

`toga_android/widgets/label.py` `Label.rehint()`:

1. It measures the `TextView` with `MeasureSpec.UNSPECIFIED` in both directions. That gives the single-line height, with wrapping off, which becomes `intrinsic.height`.
2. It measures again with the height capped at that, and uses the result as `intrinsic.width = at_least(width)`.

Pack lays the label out from those values. `rehint()` runs before any width is known, and nothing asks for the height again once Pack has decided the width. So a long label either runs off the edge or gets cut off after its first line.

Temp Tracker works around it with `theme.wrap()`, which inserts newlines by character count. That leaves lines too short on wide screens, and they can still overflow on narrow ones.

## Earlier discussion: read this first

- **#3238** "Labels should be able to flex vertically": open, labelled bug, no comments. It's the canonical issue: #4468 was closed as a duplicate of it.
- **#4468** "Height-for-width layout: word-wrapping for Label":
  - It proposed a height-for-width step in Pack, exposed as a CSS-style `white_space` Pack property.
  - It came with a GTK and Android prototype.
  - freakboy3742 closed it on 2026-06-15 as a duplicate of #3238. He said further discussion belongs on #3238 or the forum.
  - Its analysis of why Pack can't wrap is worth reading. Its design hasn't been accepted.
- **#1824** "Make Label test probes reflect wrapping and truncation": open.
- **Closed earlier attempts:** #766, the discussion that ended with "use MultilineTextInput", and #2437, a draft PR adding text wrapping on Winforms and GTK.
- **State of `main`:** local `main` (`dd833f156`, 2026-11-03) has no height-for-width or `white_space` support. Re-check against the latest `beeware/main`.

## What to do

1. **Set up:**
   - Work in a git worktree of `~/BeeWare/toga`, branched from the latest `beeware/main`, after fetching `beeware`.
   - Don't touch the main checkout: it's on the user's `cocoa-disable-window-tabbing` branch with uncommitted work.
2. **Design first:**
   - This changes the core layout engine, where the maintainers have firm views. Before writing much code, draft a short design that answers #3238's framing. Cover:
     - how Pack would ask a node for its height at a given width;
     - what a backend has to provide;
     - whether wrapping is on by default or opted into, and through which style property;
     - how it interacts with `flex`, alignment and `ScrollContainer`;
     - what each backend needs.
   - Take what's useful from #4468's analysis, but don't simply revive its PR.
   - Agree the design with the user before implementing. They may want to raise it on #3238 or the forum first.
3. **Implement**, once agreed:
   - core (Pack) first, then the Android backend;
   - the other backends where it's cheap, or a clear `NotImplemented` path where it isn't;
   - core tests with the dummy backend;
   - Label probe updates, if the design calls for them;
   - a changenote in `changes/`.
4. **Testing:**
   - Run the core test suite.
   - Run the testbed on an Android emulator, not the user's phone, which Temp Tracker is using.
   - Keep new tests minimal, and mention broader ones as an option instead of writing them.
5. **Git:** don't commit, push or open a PR unless the user asks. If they ask for a PR, follow their global instructions for BeeWare PRs: their template, every box ticked, and an `Assisted-by:` line.

## Done means

- an agreed design, then its implementation with tests and a changenote;
- fresh test results;
- how Temp Tracker can try the branch: point its `toga-core`/`toga-android` requirements at the worktree's `core` and `android` folders, and drop `theme.wrap()`.

## Related gaps found so far in the same redesign (out of scope here)

- **Buttons:** Android buttons are plain `android.widget.Button` (grey, all caps). The brief for that is in `notes/toga-material-button-brief.md`.
- **Back button:** there's no way for an app to handle Android's Back button, so Back on a pushed page closes the app.
- **File dialogs:** `OpenFileDialog` isn't implemented on Android. Temp Tracker calls `ACTION_OPEN_DOCUMENT` itself.
